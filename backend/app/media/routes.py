from hashlib import sha256
from uuid import UUID, uuid4

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from ..identity import authenticate
from ..chat.provider import ProviderError, decrypt_key
from ..services.common import fail, scoped
from .health import status, storage_for
from .models import MediaWork
from .schemas import CreateWork, RenderWork, SavePreferences
from .storage import MAX_FILE_BYTES, MediaStorageBusy, MediaStorageError, validate_material
from . import service
from .idempotency import media_idempotent
from .configuration import MediaModelConfigInput, config_json, current_config, runtime_settings, save_config
from .provider import MediaProvider, ProviderError as MediaProviderError


router = APIRouter(prefix="/api/v1/media")
admin_router = APIRouter()


class MediaModelConfigTestInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = Field(ge=1)


@router.get("/status")
def media_status(request: Request):
    with request.app.state.session_factory() as session:
        authenticate(request, session)
        return status(runtime_settings(session, request.app.state.settings))


@admin_router.get("/api/v1/admin/media-model-config")
def get_media_model_config(request: Request):
    with request.app.state.session_factory() as session:
        authenticate(request, session, mode="ADMIN")
        return config_json(current_config(session), request.app.state.settings)


@admin_router.put("/api/v1/admin/media-model-config")
def put_media_model_config(payload: MediaModelConfigInput, request: Request):
    with request.app.state.session_factory.begin() as session:
        actor, _ = authenticate(request, session, write=True, mode="ADMIN")
        row = save_config(session, actor, request.app.state.settings, payload)
        return config_json(row, request.app.state.settings)


@admin_router.post("/api/v1/admin/media-model-config/test")
def test_media_model_config(payload: MediaModelConfigTestInput, request: Request):
    with request.app.state.session_factory() as session:
        authenticate(request, session, write=True, mode="ADMIN")
        row = current_config(session)
        if not row or payload.version != row.version:
            fail("MEDIA_CONFIG_CONFLICT", "内容创作模型配置已更新，请刷新后重试", 409)
        if not row.api_key_ciphertext:
            fail("MEDIA_PROVIDER_REQUIRED", "请先保存 API Key，再测试连接", 409)
        try:
            key = decrypt_key(request.app.state.settings, row.api_key_ciphertext)
            MediaProvider(row.base_url, key, image_model=row.image_model, video_model=row.video_model).check_connection()
        except (ProviderError, MediaProviderError) as exc:
            fail("MEDIA_PROVIDER_CONNECTION_FAILED", str(exc), 502)
        return {"ok": True, "message": "连接成功"}


@router.get("/works")
def works(request: Request):
    with request.app.state.session_factory() as session:
        actor, _ = authenticate(request, session)
        return [service.work_json(session, row) for row in session.scalars(scoped(MediaWork, actor).order_by(MediaWork.created_at.desc()).limit(100))]


@router.get("/works/{work_id}")
def work(work_id: UUID, request: Request):
    with request.app.state.session_factory() as session:
        actor, _ = authenticate(request, session)
        return service.work_json(session, service.work_for(session, actor, work_id))


def mutate(request, route, payload, operation):
    with request.app.state.session_factory.begin() as session:
        actor, _ = authenticate(request, session, write=True)
        def perform():
            result = operation(session, actor, runtime_settings(session, request.app.state.settings))
            return result, "media_work", UUID(result["id"]), 202
        return media_idempotent(session, actor, request.headers.get("idempotency-key"), route, payload, perform)


@router.post("/works", status_code=202)
def create(payload: CreateWork, request: Request):
    data = payload.model_dump(mode="json")
    return mutate(request, "media/works", data, lambda session, actor, settings: service.create(session, actor, settings, data))


@router.post("/works/{work_id}/render", status_code=202)
def render(work_id: UUID, payload: RenderWork, request: Request):
    data = payload.model_dump(mode="json")
    return mutate(request, f"media/works/{work_id}/render", data,
                  lambda session, actor, settings: service.rerender(session, actor, settings, work_id, data))


@router.get("/preferences")
def preferences(request: Request):
    with request.app.state.session_factory() as session:
        actor, _ = authenticate(request, session)
        return service.get_preferences(session, actor)


@router.put("/preferences")
def save_preferences(payload: SavePreferences, request: Request):
    with request.app.state.session_factory.begin() as session:
        actor, _ = authenticate(request, session, write=True)
        return service.save_preferences(session, actor, payload.model_dump(mode="json"))


@router.delete("/preferences")
def delete_preferences(request: Request, version: int):
    with request.app.state.session_factory.begin() as session:
        actor, _ = authenticate(request, session, write=True)
        return service.delete_preferences(session, actor, version)


@router.post("/works/{work_id}/retry", status_code=202)
def retry(work_id: UUID, request: Request):
    return mutate(request, f"media/works/{work_id}/retry", {},
                  lambda session, actor, settings: service.retry(session, actor, settings, work_id))


@router.post("/assets")
async def upload(request: Request):
    # Authenticate and CSRF-check before parsing or spooling any multipart content.
    def check_auth():
        with request.app.state.session_factory() as session:
            authenticate(request, session, write=True)
    await run_in_threadpool(check_auth)
    key = request.headers.get("idempotency-key")
    if not key or not 8 <= len(key) <= 200:
        fail("IDEMPOTENCY_KEY_REQUIRED", "请为该操作提供幂等标识", 400)
    async with request.form(max_files=1, max_fields=0) as form:
        file = form.get("file")
        if not file or not hasattr(file, "file") or len(form) != 1:
            fail("MEDIA_FILE_REQUIRED", "请上传一个 file 素材文件", 422)
        return await run_in_threadpool(_store_upload, request, file, key)


def _store_upload(request, file, key):
    with request.app.state.session_factory() as session:
        settings = runtime_settings(session, request.app.state.settings)
    storage = storage_for(settings)
    staging = None
    try:
        # Disabled media never creates a directory or accepts new material.
        if not settings.media_enabled:
            fail("MEDIA_NOT_READY", "媒体制作未启用")
        storage.ensure()
        staging = storage.path(uuid4(), ".part")
        size = 0
        digest = sha256()
        with storage.reserve(MAX_FILE_BYTES):
            with staging.open("wb") as target:
                while chunk := file.file.read(64 * 1024):
                    size += len(chunk)
                    if size > MAX_FILE_BYTES:
                        fail("MEDIA_FILE_TOO_LARGE", "单个素材不能超过 50MB", 413)
                    target.write(chunk)
                    digest.update(chunk)
        info = validate_material(staging, file.content_type)
        with request.app.state.session_factory.begin() as session:
            actor, _ = authenticate(request, session, write=True)
            def perform():
                result = service.save_upload(session, actor, settings, staging, info)
                return result, "media_asset", UUID(result["id"]), 200
            return media_idempotent(session, actor, key, "media/assets", {"sha256": digest.hexdigest(), "content_type": info["content_type"]}, perform)
    except MediaStorageBusy as exc:
        fail("MEDIA_STORAGE_BUSY", str(exc), 409)
    except MediaStorageError as exc:
        fail("MEDIA_MATERIAL_INVALID", str(exc), 422)
    except OSError:
        fail("MEDIA_STORAGE_UNAVAILABLE", "媒体存储不可用，请检查目录权限与空间", 409)
    finally:
        if staging:
            staging.unlink(missing_ok=True)


@router.get("/assets/{asset_id}/download")
def download(asset_id: UUID, request: Request, download: bool = False):
    with request.app.state.session_factory() as session:
        actor, _ = authenticate(request, session)
        row = service.asset_for(session, actor, asset_id)
        try:
            path = storage_for(request.app.state.settings).resolve(row.storage_key)
        except MediaStorageError:
            fail("MEDIA_ASSET_NOT_FOUND", "媒体文件不可用", 404)
        if not path.is_file():
            fail("MEDIA_ASSET_NOT_FOUND", "媒体文件暂不可用，请检查持久卷", 404)
        return FileResponse(path, media_type=row.content_type, filename=f"media-{row.id}" + path.suffix,
                            content_disposition_type="attachment" if download else "inline")
