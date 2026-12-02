from hashlib import sha256
from pathlib import Path
from uuid import UUID, uuid4
import time

from sqlalchemy import select, update

from ..models import PackageDraft, PackageInput, Store
from ..services.common import audit, fail, scope_values, scoped
from .health import require_ready, storage_for
from .models import MediaAsset, MediaStep, MediaWork, MediaPreference
from .schemas import EditingPreferences, EditPlan
from .render import validate_copy_layout


def asset_for(session, actor, asset_id):
    row = session.scalar(scoped(MediaAsset, actor).where(MediaAsset.id == asset_id))
    if not row:
        fail("MEDIA_ASSET_NOT_FOUND", "没有该媒体素材", 404)
    return row


def asset_json(row):
    url = f"/api/v1/media/assets/{row.id}/download"
    return {"id": str(row.id), "kind": row.kind, "filename": row.filename, "url": url,
            "download_url": url + "?download=true", "size_bytes": row.size_bytes}


def work_for(session, actor, work_id, *, lock=False):
    query = scoped(MediaWork, actor).where(MediaWork.id == work_id)
    row = session.scalar(query.with_for_update() if lock else query)
    if not row:
        fail("MEDIA_WORK_NOT_FOUND", "没有该媒体作品", 404)
    return row


def work_json(session, row):
    assets = []
    for ref in row.assets:
        asset = session.scalar(select(MediaAsset).where(MediaAsset.id == UUID(ref["asset_id"]),
                                  MediaAsset.tenant_id == row.tenant_id, MediaAsset.store_id == row.store_id))
        if asset:
            assets.append({**ref, **asset_json(asset)})
    output_id, cover_id = row.outputs.get("output"), row.outputs.get("cover")
    step = session.scalar(select(MediaStep).where(MediaStep.work_id == row.id))
    return {"id": str(row.id), "kind": row.kind, "status": row.status, "title": row.title,
            "selling_points": row.selling_points, "price_text": row.price_text, "progress": row.progress,
            "error": row.error, "created_at": row.created_at.isoformat(), "assets": assets,
            "can_retry": can_retry(row, step),
            "editing": {key: value for key, value in (row.editing or {}).items()
                        if key not in {"steps", "memory_notes"}},
            "warnings": (row.editing or {}).get("warnings", []),
            "output_url": f"/api/v1/media/assets/{output_id}/download" if output_id else None,
            "cover_url": f"/api/v1/media/assets/{cover_id}/download" if cover_id else None}


def can_retry(row, step):
    analysis_steps = (getattr(row, "editing", None) or {}).get("steps", {})
    safe_analysis = all(value.get("status") not in {"submitting", "unknown", "failed"} for value in analysis_steps.values())
    return safe_analysis and row.status in {"failed", "unknown"} and not (step and (
        step.status in {"unknown", "failed"} or (step.status == "submitting" and not step.provider_request_id)))


def _check_copy_layout(kind, payload):
    try:
        validate_copy_layout(kind, **{key: payload[key] for key in ("title", "selling_points", "price_text")})
    except RuntimeError:
        fail("MEDIA_COPY_LAYOUT", "文案超出模板可显示范围，请减少换行或缩短后重试", 422)


def save_upload(session, actor, settings, staging, info):
    require_ready(settings)
    storage = storage_for(settings)
    asset_id = uuid4()
    final = storage.path(asset_id, info["suffix"])
    with storage.reserve(0):  # staging is already counted; rename uses no extra space
        Path(staging).replace(final)
    row = MediaAsset(id=asset_id, **scope_values(actor), kind=info["kind"], filename="素材-" + asset_id.hex[:8] + info["suffix"],
                     storage_key=final.name, content_type=info["content_type"], size_bytes=final.stat().st_size,
                     sha256=sha256(final.read_bytes()).hexdigest(), role="upload")
    session.add(row)
    session.flush()
    audit(session, actor, "MEDIA_UPLOAD", "media_asset", row.id)
    return asset_json(row)


def create(session, actor, settings, payload):
    refs = payload["assets"]
    if len({ref["asset_id"] for ref in refs}) != len(refs):
        fail("MEDIA_DUPLICATE_ASSET", "同一素材只需选择一次", 422)
    materials = [asset_for(session, actor, UUID(ref["asset_id"])) for ref in refs]
    if sum(row.size_bytes for row in materials) > 200 * 1024 * 1024:
        fail("MEDIA_MATERIAL_TOTAL", "一个作品的素材总大小不能超过 200MB", 422)
    if any(row.role != "upload" for row in materials):
        fail("MEDIA_UPLOAD_REQUIRED", "请选择您上传的真实素材", 422)
    editing = payload.get("editing")
    kind, allow_ai = payload["kind"], False if editing else payload["allow_ai"]
    if kind == "image":
        if any(row.kind != "image" for row in materials):
            fail("MEDIA_IMAGE_REQUIRED", "图片作品只能使用图片素材", 422)
        if len(materials) > 1:
            fail("MEDIA_IMAGE_COUNT", "图片模板最多选择一张真实照片", 422)
        if not allow_ai and not materials:
            fail("MEDIA_MATERIAL_REQUIRED", "关闭 AI 时请上传一张真实照片", 422)
    else:
        if not materials:
            fail("MEDIA_MATERIAL_REQUIRED", "视频至少需要一份真实图片或视频素材", 422)
        missing = {"dish", "making", "store"} - {ref["tag"] for ref in refs}
        if allow_ai and len(missing) > 1:
            fail("MEDIA_MORE_MATERIALS", "最多补一个 AI 镜头，请至少提供菜品、制作、门店中的两类真实素材，或关闭 AI 使用已有素材剪辑", 422)
    if editing:
        reference_id = editing.get("reference_asset_id")
        if reference_id:
            reference = asset_for(session, actor, UUID(reference_id))
            if reference.kind != "video" or reference.role != "upload":
                fail("MEDIA_REFERENCE_REQUIRED", "参考样片必须是上传的视频", 422)
            if reference.id in {asset.id for asset in materials}:
                fail("MEDIA_REFERENCE_SEPARATE", "参考视频不能作为本店素材使用，请另外上传本店素材", 422)
            if sum(row.size_bytes for row in materials) + reference.size_bytes > 200 * 1024 * 1024:
                fail("MEDIA_MATERIAL_TOTAL", "含参考视频的素材总大小不能超过 200MB", 422)
        from ..merchant_ai.service import resolve_model
        for capability in ("vision", "asr", "planner"):
            if editing.get("use_" + capability) and not resolve_model(session, settings, actor.tenant_id, actor.store_id, capability):
                fail("MERCHANT_MODEL_REQUIRED", f"请先配置本店的 {capability} 服务，或关闭该项分析", 422)
        preference = session.scalar(scoped(MediaPreference, actor))
        editing = {**editing, "steps": {}, "warnings": []}
        if editing.get("remember_preferences"):
            preferences = {key: editing[key] for key in EditingPreferences.model_fields}
            # A reference file is specific to a project; never reuse its rights checkbox from memory.
            if preferences["music_source"] == "reference":
                preferences["music_source"] = "original"
            save_preferences(session, actor, {"expected_version": preference.version if preference else 0,
                "preferences": preferences, "notes": preference.notes if preference else ""})
    needs_provider = allow_ai and (kind == "image" or bool(missing))
    require_ready(settings, kind, needs_provider=needs_provider, local_only=not needs_provider)
    _check_copy_layout(kind, payload)
    package_id = payload.get("package_id")
    if package_id and not any(session.scalar(scoped(model, actor).where(model.id == UUID(package_id)))
                              for model in (PackageDraft, PackageInput)):
        fail("MEDIA_PACKAGE_NOT_FOUND", "没有该门店套餐", 404)
    row = MediaWork(**scope_values(actor), kind=kind, title=payload["title"], selling_points=payload["selling_points"],
                    price_text=payload["price_text"], assets=refs, allow_ai=allow_ai,
                    package_id=UUID(package_id) if package_id else None, editing=editing or {})
    session.add(row)
    session.flush()
    audit(session, actor, "MEDIA_CREATE", "media_work", row.id)
    return work_json(session, row)


def rerender(session, actor, settings, work_id, payload):
    row = work_for(session, actor, work_id, lock=True)
    if row.status in {"queued", "running", "unknown"}:
        fail("MEDIA_WORK_BUSY", "请等待当前制作结束后再修改文案")
    if row.status != "succeeded":
        fail("MEDIA_RENDER_REQUIRES_RESULT", "请先安全重试完成原作品，再修改文案")
    require_ready(settings, row.kind, local_only=True)
    _check_copy_layout(row.kind, payload)
    if payload.get("plan") is not None:
        if row.kind != "video" or not row.editing:
            fail("MEDIA_PLAN_UNAVAILABLE", "该作品不支持时间线调整", 422)
        plan = EditPlan.model_validate(payload["plan"]).model_dump(mode="json")
        validate_plan_assets(session, actor, row, plan, settings)
        row.editing = {**row.editing, "plan": plan, "plan_manual": True}
    elif row.editing:
        # Copy-only changes refresh only marketing captions, leaving transcribed speech intact.
        row.editing = {**row.editing, "copy_changed": True}
    for key in ("title", "selling_points", "price_text"):
        setattr(row, key, payload[key])
    row.status, row.error, row.progress = "queued", None, 0
    row.revision += 1
    session.flush()
    audit(session, actor, "MEDIA_RENDER", "media_work", row.id)
    return work_json(session, row)


def validate_plan_assets(session, actor, work, plan, settings):
    from .render import probe_video
    allowed = {ref["asset_id"] for ref in work.assets}
    durations = {}
    for segment in plan["segments"]:
        if segment["asset_id"] not in allowed:
            fail("MEDIA_PLAN_SCOPE", "片段只能使用此作品的本店素材", 422)
        asset = asset_for(session, actor, UUID(segment["asset_id"]))
        if asset.kind == "video":
            if asset.id not in durations:
                durations[asset.id] = probe_video(storage_for(settings).resolve(asset.storage_key))["duration"]
            if segment["input_start"] + segment["duration"] > durations[asset.id] + .08:
                fail("MEDIA_PLAN_BOUNDS", "片段超出原视频时长", 422)
        elif segment["input_start"] != 0:
            fail("MEDIA_PLAN_BOUNDS", "图片的开始时间应为 0", 422)
    if plan["music_source"] == "reference" and not (work.editing.get("reference_asset_id") and work.editing.get("reference_audio_authorized")):
        fail("MEDIA_AUDIO_PERMISSION", "该作品没有确认参考音轨使用授权", 422)


def preferences_json(row):
    return {"version": row.version if row else 0,
            "saved": bool(row and (row.preferences or row.notes)),
            "preferences": row.preferences if row and row.preferences else EditingPreferences().model_dump(),
            "notes": row.notes if row else ""}


def get_preferences(session, actor):
    return preferences_json(session.scalar(scoped(MediaPreference, actor)))


def save_preferences(session, actor, data):
    session.scalar(select(Store).where(Store.id == actor.store_id, Store.tenant_id == actor.tenant_id).with_for_update())
    row = session.scalar(scoped(MediaPreference, actor).with_for_update())
    if data["expected_version"] != (row.version if row else 0):
        fail("MEDIA_MEMORY_CONFLICT", "门店记忆已更新，请刷新后重试", 409)
    if row:
        row.version += 1
    else:
        row = MediaPreference(**scope_values(actor), version=1)
        session.add(row)
    row.preferences = data["preferences"]
    row.notes = data["notes"].strip()
    session.flush()
    audit(session, actor, "MEDIA_MEMORY_SAVE", "media_preference", row.id)
    return preferences_json(row)


def delete_preferences(session, actor, expected_version):
    session.scalar(select(Store).where(Store.id == actor.store_id, Store.tenant_id == actor.tenant_id).with_for_update())
    row = session.scalar(scoped(MediaPreference, actor).with_for_update())
    if expected_version != (row.version if row else 0):
        fail("MEDIA_MEMORY_CONFLICT", "门店记忆已更新，请刷新后重试", 409)
    if row:
        row.version += 1
    else:
        row = MediaPreference(**scope_values(actor), version=1)
        session.add(row)
    row.preferences, row.notes = {}, ""
    # Retain the version so a stale editor cannot restore deleted memory.
    session.execute(update(MediaWork).where(MediaWork.tenant_id == actor.tenant_id,
                    MediaWork.store_id == actor.store_id).values(
                        editing=MediaWork.editing.op("-")("memory_notes")))
    session.flush()
    audit(session, actor, "MEDIA_MEMORY_DELETE", "media_preference", row.id)
    return preferences_json(row)


def retry(session, actor, settings, work_id):
    row = work_for(session, actor, work_id, lock=True)
    if row.status not in {"failed", "unknown"}:
        fail("MEDIA_RETRY_STATE", "当前作品不需要重试")
    step = session.scalar(select(MediaStep).where(MediaStep.work_id == row.id))
    if not can_retry(row, step):
        fail("MEDIA_SUBMISSION_UNKNOWN", "该次 AI 提交已计入额度且无法安全重发，请联系服务商核对；原记录和素材已保留")
    require_ready(settings, row.kind, local_only=True)
    if step and step.status == "polling":
        step.result = {**step.result, "poll_started_at": time.time()}
    row.status, row.error, row.progress = "queued", None, 0
    session.flush()
    audit(session, actor, "MEDIA_RETRY", "media_work", row.id)
    return work_json(session, row)
