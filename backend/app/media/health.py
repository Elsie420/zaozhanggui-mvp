import os
from pathlib import Path
import shutil
import time

from .storage import Storage, MediaStorageBusy, MediaStorageError


def render_reserve(kind):
    return (220 if kind == "video" else 20) * 1024 * 1024


def preflight(settings, kind, *, generate=False):
    storage = storage_for(settings)
    # Includes the retained generated source AND bounded render working space.
    size = render_reserve(kind) + (50 * 1024 * 1024 if generate else 0)
    with storage.reserve(size):
        pass


def storage_for(settings):
    return Storage(settings.media_storage_dir, settings.media_storage_limit_mb * 1024 * 1024)


def api_key(settings):
    key = settings.media_api_key
    return key.get_secret_value() if hasattr(key, "get_secret_value") else (key or "")


def write_heartbeat(root):
    root = Path(root)
    target = root / ".worker-heartbeat"
    temp = root / f".worker-heartbeat-{os.getpid()}"
    temp.write_text(str(time.time()), encoding="ascii")
    temp.replace(target)


def worker_ready(root):
    try:
        stamp = (Path(root) / ".worker-heartbeat").stat().st_mtime
        return -5 <= time.time() - stamp <= 20
    except OSError:
        return False


def status(settings):
    configured = bool(api_key(settings))
    result = {"enabled": settings.media_enabled, "configured": configured, "image_ready": False,
              "video_ready": False, "worker_ready": False, "message": "媒体制作未启用",
              "limits": {"max_assets": 10, "file_mb": 50, "upload_mb": 200, "daily_calls": settings.media_daily_call_limit,
                         "storage_mb": settings.media_storage_limit_mb, "video_seconds": 20}}
    if not settings.media_enabled:
        return result
    try:
        storage_for(settings).ensure()
        from .render import find_font
        if not find_font():
            result["message"] = "缺少中文字体，暂不能制作媒体"
            return result
        result["worker_ready"] = worker_ready(settings.media_storage_dir)
        if not result["worker_ready"]:
            result["message"] = "媒体 Worker 尚未就绪，请稍后刷新或请管理员检查"
            return result
        result["image_ready"] = configured
        result["video_ready"] = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))
        try:
            preflight(settings, "image", generate=True)
        except MediaStorageBusy:
            raise
        except MediaStorageError:
            result["image_ready"] = False
        try:
            preflight(settings, "video")
        except MediaStorageBusy:
            raise
        except MediaStorageError:
            result["video_ready"] = False
        if not result["video_ready"]:
            result["message"] = "视频制作需要 FFmpeg 和至少 220MB 媒体可用空间；AI 补镜头需要 270MB"
        elif configured and not result["image_ready"]:
            result["message"] = "图片制作至少需要 70MB 媒体可用空间"
        elif not configured:
            result["message"] = "可使用真实素材剪辑；AI 生成需配置独立媒体密钥"
        else:
            result["message"] = "媒体制作已就绪"
    except (OSError, MediaStorageError) as exc:
        if isinstance(exc, MediaStorageBusy):
            result["image_ready"] = result["video_ready"] = False
        result["message"] = str(exc) if isinstance(exc, MediaStorageError) else "媒体存储目录不可用，请检查挂载和权限"
    return result


def require_ready(settings, kind=None, *, needs_provider=False, local_only=False):
    from ..services.common import fail
    health = status(settings)
    if not health["enabled"] or not health["worker_ready"]:
        fail("MEDIA_NOT_READY", health["message"])
    if kind and not (local_only and kind == "image") and not health[f"{kind}_ready"]:
        fail("MEDIA_NOT_READY", health["message"])
    if needs_provider and not health["configured"]:
        fail("MEDIA_PROVIDER_REQUIRED", "请配置独立的媒体服务密钥，或关闭 AI 补镜头")
    if kind:
        try:
            preflight(settings, kind, generate=needs_provider)
        except MediaStorageError as exc:
            fail("MEDIA_STORAGE_QUOTA", str(exc))
    return health
