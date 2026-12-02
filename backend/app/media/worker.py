"""Single independent media executor. Durable submission ledger prevents double billing.

Run with ``python -m app.media.worker`` in the same image as the API. A PostgreSQL
session advisory lock survives transaction commits and is released on process exit.
"""
import base64
import binascii
from datetime import datetime
from hashlib import sha256
from pathlib import Path
import signal
import tempfile
import threading
import time
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import select, text, func

from ..config import get_settings
from ..db import SessionLocal
from ..models import Store  # registers prerequisites before media tables
from .health import api_key, storage_for, write_heartbeat, preflight, render_reserve
from .configuration import runtime_settings
from .models import MediaAsset, MediaStep, MediaWork
from .provider import MediaProvider, ProviderError, SubmissionUnknown
from .render import render_image, render_video
from .storage import MAX_FILE_BYTES, MediaStorageError, download_remote, validate_material
from .analysis import AnalysisUncertain


LOCK_ID = 831702617641
CATEGORY_ORDER = {"dish": 0, "making": 1, "store": 2, "person": 3}


def _provider(settings):
    key = api_key(settings)
    if not key:
        raise ProviderError("媒体服务密钥未配置，无法生成或查询 AI 素材")
    return MediaProvider(settings.media_base_url, key, image_model=settings.media_image_model, video_model=settings.media_video_model)


def _save_asset(session, work, storage, path, info, role):
    asset_id = uuid4()
    final = storage.path(asset_id, info["suffix"])
    Path(path).replace(final)
    asset = MediaAsset(id=asset_id, tenant_id=work.tenant_id, store_id=work.store_id, work_id=work.id,
                       kind=info["kind"], filename=f"{role}-{asset_id.hex[:8]}{info['suffix']}", storage_key=final.name,
                       content_type=info["content_type"], size_bytes=final.stat().st_size,
                       sha256=sha256(final.read_bytes()).hexdigest(), role=role)
    session.add(asset)
    session.flush()
    return asset


def _materialize(session, work, step, settings, *, result=None):
    storage = storage_for(settings)
    result = result or step.result
    with storage.reserve(MAX_FILE_BYTES):
        staging = storage.path(uuid4(), ".part")
        try:
            if "url" in result:
                download_remote(result["url"], staging)
            elif "b64_json" in result:
                encoded = result["b64_json"]
                if len(encoded) > (MAX_FILE_BYTES * 4 // 3 + 4):
                    raise MediaStorageError("生成图片超过 50MB 限制")
                try:
                    decoded = base64.b64decode(encoded, validate=True)
                except (ValueError, binascii.Error):
                    raise MediaStorageError("生成图片编码无效") from None
                if len(decoded) > MAX_FILE_BYTES:
                    raise MediaStorageError("生成图片超过 50MB 限制")
                staging.write_bytes(decoded)
            else:
                raise MediaStorageError("没有可恢复的生成结果")
            info = validate_material(staging, "video/mp4" if work.kind == "video" else None)
            expected = "video" if work.kind == "video" else "image"
            if info["kind"] != expected:
                raise MediaStorageError("生成结果媒体类型无效")
            asset = _save_asset(session, work, storage, staging, info, "shot" if work.kind == "video" else "background")
            step.asset_id, step.status, step.result = asset.id, "succeeded", {}
            session.commit()
            return storage.resolve(asset.storage_key)
        finally:
            staging.unlink(missing_ok=True)


def _prompt(work, missing=None):
    # Prices and exact marketing copy are applied locally. Never ask AI to invent them.
    subject = f"餐饮店宣传视觉，菜品主题：{work.title}。卖点参考：{work.selling_points}。"
    if work.kind == "image":
        return subject + "生成一张精致、美味、自然光的竖版餐饮摄影背景。主食物居中，顶部与底部留白。画面不要任何文字、标识、数字、价格或水印。"
    category = {"dish": "菜品近景", "making": "厨房制作过程", "store": "温暖小店环境"}.get(missing, "餐饮氛围")
    return subject + f"生成5秒横屏{category}镜头，真实摄影风格，平稳缓慢运镜，不含人物正脸、文字、价格、标识和水印。此镜头为AI创意补充。"


def _generation(session, work, settings, provider=None):
    """Return stored path, None while polling. Only new steps can POST once."""
    key = "image_background" if work.kind == "image" else "video_shot"
    step = session.scalar(select(MediaStep).where(MediaStep.work_id == work.id, MediaStep.step_key == key))
    if step and step.status == "succeeded":
        asset = session.get(MediaAsset, step.asset_id)
        path = storage_for(settings).resolve(asset.storage_key) if asset else None
        if not path or not path.is_file():
            raise MediaStorageError("已生成素材文件缺失，请恢复媒体持久卷；不会重新调用 AI")
        return path
    if step and step.status in {"unknown", "failed"}:
        raise SubmissionUnknown("原 AI 提交无法安全重发，请联系服务商核对；素材记录已保留")
    if step and step.status == "submitting":
        step.status = "unknown"
        session.commit()
        raise SubmissionUnknown("上次 AI 提交中断，是否扣费无法确认；为避免重复扣费已停止自动提交")
    if not step:
        # Serialize all callers at the store row and count every reserved call,
        # including failures and unknown acknowledgements, in Shanghai local date.
        session.scalar(select(Store).where(Store.id == work.store_id, Store.tenant_id == work.tenant_id).with_for_update())
        today = datetime.now(ZoneInfo("Asia/Shanghai")).date()
        count = session.scalar(select(func.count()).select_from(MediaStep).where(MediaStep.tenant_id == work.tenant_id,
                                        MediaStep.store_id == work.store_id, MediaStep.budget_date == today))
        if count >= settings.media_daily_call_limit:
            raise ProviderError("本店今日媒体 AI 调用额度已用完，请明天重试")
        preflight(settings, work.kind, generate=True)
        step = MediaStep(tenant_id=work.tenant_id, store_id=work.store_id, work_id=work.id,
                         step_key=key, status="submitting", budget_date=today)
        session.add(step)
        session.commit()  # persisted BEFORE crossing the paid-call network boundary
        missing = next(iter({"dish", "making", "store"} - {ref["tag"] for ref in work.assets}), None)
        try:
            provider = provider or _provider(settings)
            if work.kind == "image":
                result = provider.image(_prompt(work))
                if "url" in result:
                    step.status, step.result = "received", result
                    session.commit()  # URL can be downloaded again after restart
                # Base64 never enters PostgreSQL. If process dies before the asset
                # commit the submitting state deliberately becomes unknown.
                return _materialize(session, work, step, settings, result=result)
            step.provider_request_id = provider.submit_video(_prompt(work, missing))
            step.status = "polling"
            step.result = {"poll_started_at": time.time()}
            session.commit()  # original request ID is durable before any polling
        except SubmissionUnknown:
            step.status = "unknown"
            session.commit()
            raise
        except ProviderError:
            step.status = "failed"
            session.commit()
            raise
    if step.status == "received":
        return _materialize(session, work, step, settings)
    if step.status == "polling":
        started = step.result.get("poll_started_at", step.created_at.timestamp())
        if time.time() - started > 20 * 60:
            raise ProviderError("视频生成等待超过 20 分钟，已释放队列；可安全重试查询原请求，不会重新提交")
        provider = provider or _provider(settings)
        result = provider.poll_video(step.provider_request_id)
        if result["status"] != "done":
            return None
        step.status, step.result = "received", {"url": result["url"]}
        session.commit()
        return _materialize(session, work, step, settings)
    raise SubmissionUnknown("生成步骤状态无法安全恢复")


def _execute_editing(session, work, settings):
    from .analysis import analyze
    from .editing import planned
    from .editing_render import render_edit
    storage = storage_for(settings)
    storage.ensure()
    materials = []
    for ref in work.assets:
        asset = session.scalar(select(MediaAsset).where(MediaAsset.id == UUID(ref["asset_id"]),
                               MediaAsset.tenant_id == work.tenant_id, MediaAsset.store_id == work.store_id))
        if not asset or not storage.resolve(asset.storage_key).is_file():
            raise MediaStorageError("本店原素材缺失，请恢复媒体持久卷")
        materials.append({**ref, "kind": asset.kind, "path": storage.resolve(asset.storage_key)})
    reference = None
    if work.editing.get("reference_asset_id"):
        asset = session.scalar(select(MediaAsset).where(MediaAsset.id == UUID(work.editing["reference_asset_id"]),
                               MediaAsset.tenant_id == work.tenant_id, MediaAsset.store_id == work.store_id))
        if not asset or not storage.resolve(asset.storage_key).is_file():
            raise MediaStorageError("参考样片缺失，请恢复媒体持久卷")
        reference = storage.resolve(asset.storage_key)
    with storage.reserve(render_reserve("video")):
        with tempfile.TemporaryDirectory(prefix="reference-work-", dir=storage.root) as folder:
            temp = Path(folder)
            work.progress = 12
            session.commit()
            analysis = analyze(session, work, settings, materials, reference, temp)
            work.progress = 40
            session.commit()
            plan = planned(session, work, settings, materials, analysis)
            work.progress = 60
            session.commit()
            output, cover = temp / "output.mp4", temp / "cover.jpg"
            render_edit(plan, materials, output, cover, title=work.title, reference=reference, threads=settings.media_ffmpeg_threads)
            main_asset = _save_asset(session, work, storage, output, validate_material(output, "video/mp4"), "output")
            cover_asset = _save_asset(session, work, storage, cover, validate_material(cover, "image/jpeg"), "cover")
            work.outputs = {"output": str(main_asset.id), "cover": str(cover_asset.id)}
            work.status, work.progress, work.error = "succeeded", 100, None
            session.commit()


def _execute(session, work, settings, provider):
    if getattr(work, "editing", None):
        return _execute_editing(session, work, settings)
    storage = storage_for(settings)
    storage.ensure()
    refs = sorted(work.assets, key=lambda ref: CATEGORY_ORDER[ref["tag"]])
    materials = []
    for ref in refs:
        asset = session.scalar(select(MediaAsset).where(MediaAsset.id == UUID(ref["asset_id"]),
                               MediaAsset.tenant_id == work.tenant_id, MediaAsset.store_id == work.store_id))
        if not asset:
            raise MediaStorageError("原始素材记录缺失")
        path = storage.resolve(asset.storage_key)
        if not path.is_file():
            raise MediaStorageError("原始素材文件缺失，请检查媒体持久卷")
        materials.append((path, asset.kind))
    existing_step = session.scalar(select(MediaStep).where(MediaStep.work_id == work.id))
    missing = {"dish", "making", "store"} - {ref["tag"] for ref in work.assets}
    needs_generation = bool(existing_step) or (work.allow_ai and (work.kind == "image" or bool(missing)))
    generated = _generation(session, work, settings, provider) if needs_generation else None
    if needs_generation and generated is None:
        work.progress = 35
        session.commit()
        return
    work.progress = 65
    session.commit()
    # Reserve bounded transient space for source conversions, segments, final and
    # covers. Uploads share this cross-process lock and cannot overrun the quota.
    reserve = render_reserve(work.kind)
    with storage.reserve(reserve):
        with tempfile.TemporaryDirectory(prefix="work-", dir=storage.root) as temp:
            temp = Path(temp)
            output, cover = temp / ("output.mp4" if work.kind == "video" else "output.jpg"), temp / "cover.jpg"
            kwargs = {"title": work.title, "selling_points": work.selling_points, "price_text": work.price_text}
            if work.kind == "image":
                background = generated or (materials[0][0] if materials else None)
                if not background:
                    raise MediaStorageError("请提供图片素材")
                render_image(background, output, cover, photo=materials[0][0] if generated and materials else None, **kwargs)
            else:
                if generated:
                    generated_tag = next((tag for tag in CATEGORY_ORDER if tag in missing), None)
                    insert_at = sum(CATEGORY_ORDER[ref["tag"]] < CATEGORY_ORDER[generated_tag] for ref in refs) if generated_tag else len(materials)
                    materials.insert(insert_at, (generated, "video", 4))
                render_video(materials, output, cover, threads=settings.media_ffmpeg_threads, **kwargs)
            output_info = validate_material(output, "video/mp4" if work.kind == "video" else "image/jpeg")
            cover_info = validate_material(cover, "image/jpeg")
            main_asset = _save_asset(session, work, storage, output, output_info, "output")
            cover_asset = _save_asset(session, work, storage, cover, cover_info, "cover")
            work.outputs = {"output": str(main_asset.id), "cover": str(cover_asset.id)}
            work.status, work.progress, work.error = "succeeded", 100, None
            session.commit()


def process_one(session_factory, settings, *, provider=None, raise_errors=False):
    if not settings.media_enabled:
        return False
    with session_factory() as probe:
        bind = probe.get_bind()
    with bind.connect() as lock:
        acquired = lock.scalar(text("SELECT pg_try_advisory_lock(:key)"), {"key": LOCK_ID})
        lock.commit()
        if not acquired:
            return False
        try:
            with session_factory() as session:
                work = session.scalar(select(MediaWork).where(MediaWork.status.in_(["queued", "running"]))
                                      .order_by((MediaWork.status == "running").desc(), MediaWork.created_at).limit(1).with_for_update(skip_locked=True))
                if not work:
                    return False
                work_id = work.id
                work.status, work.error = "running", None
                session.commit()
                try:
                    _execute(session, work, settings, provider)
                except Exception as exc:
                    session.rollback()
                    work = session.get(MediaWork, work_id)
                    step = session.scalar(select(MediaStep).where(MediaStep.work_id == work_id))
                    uncertain = isinstance(exc, (SubmissionUnknown, AnalysisUncertain)) or bool(step and step.status == "submitting" and not step.provider_request_id)
                    if uncertain and step:
                        step.status = "unknown"
                    work.status = "unknown" if uncertain else "failed"
                    work.error = str(exc)[:500] if isinstance(exc, (ProviderError, MediaStorageError, RuntimeError)) else "媒体制作失败，请检查素材与运行环境后安全重试"
                    session.commit()
                    if raise_errors:
                        raise
                return True
        finally:
            lock.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": LOCK_ID})
            lock.commit()


def _heartbeat_loop(stopped, storage_dir):
    while not stopped.is_set():
        try:
            write_heartbeat(storage_dir)
        except OSError:
            stopped.set()
        stopped.wait(5)


def main():
    base_settings = get_settings()
    storage_for(base_settings).ensure()
    stopped = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stopped.set())
    thread = threading.Thread(target=_heartbeat_loop, args=(stopped, base_settings.media_storage_dir), daemon=True)
    thread.start()
    try:
        while not stopped.is_set():
            try:
                with SessionLocal() as session:
                    runtime = runtime_settings(session, base_settings)
                process_one(SessionLocal, runtime)
            except Exception:
                # No provider body, URLs or credentials are logged.
                pass
            stopped.wait(5)  # documented polling cadence, concurrency exactly one
    finally:
        stopped.set()
        thread.join(timeout=6)
        (Path(base_settings.media_storage_dir) / ".worker-heartbeat").unlink(missing_ok=True)


if __name__ == "__main__":
    main()
