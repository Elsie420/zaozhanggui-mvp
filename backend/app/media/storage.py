"""Bounded local storage and public HTTPS downloads with pinned DNS resolution."""
from contextlib import contextmanager
import errno
import http.client
import ipaddress
import os
from pathlib import Path
import shutil
import socket
import ssl
import threading
import time
from urllib.parse import urlsplit, urljoin
from uuid import UUID, uuid4


MAX_FILE_BYTES = 50 * 1024 * 1024
MAX_UPLOAD_BYTES = 200 * 1024 * 1024
MIN_FREE_BYTES = 256 * 1024 * 1024
LOCK_UNSUPPORTED = frozenset({
    errno.ENOLCK, errno.EINVAL, getattr(errno, "ENOTSUP", errno.EINVAL),
    getattr(errno, "EOPNOTSUPP", errno.EINVAL),
})
_FALLBACK_LOCK = threading.Lock()


class MediaStorageError(RuntimeError):
    pass


class MediaStorageBusy(MediaStorageError):
    pass


class Storage:
    def __init__(self, root, limit_bytes):
        self.requested_root = Path(root)
        self.root = self.requested_root.resolve()
        self.limit_bytes = limit_bytes

    def ensure(self):
        if not self.requested_root.is_absolute():
            raise MediaStorageError("MEDIA_STORAGE_DIR 必须是绝对路径")
        if any(p.is_symlink() for p in (self.requested_root, *self.requested_root.parents)):
            raise MediaStorageError("媒体目录不能通过符号链接访问")
        database = Path(os.environ.get("PGDATA", "/var/lib/postgresql/15/data")).resolve()
        if self.root == database or self.root.is_relative_to(database) or database.is_relative_to(self.root):
            raise MediaStorageError("媒体目录不能与 PostgreSQL 数据目录重叠")
        # Do not store media inside the embedded PostgreSQL cluster or vice versa.
        if any((parent / "PG_VERSION").exists() for parent in (self.root, *self.root.parents)):
            raise MediaStorageError("媒体目录不能使用 PostgreSQL 数据目录")
        self.root.mkdir(parents=True, exist_ok=True)
        probe = self.root / (".probe-" + uuid4().hex)
        try:
            probe.write_bytes(b"")
        finally:
            probe.unlink(missing_ok=True)
        free = self._free_bytes()
        if free is not None and free < MIN_FREE_BYTES:
            raise MediaStorageError("媒体磁盘剩余空间不足")

    def _free_bytes(self):
        try:
            free = shutil.disk_usage(self.root).free
        except OSError:
            return None
        return free if free > 0 else None

    def usage(self):
        return sum(p.stat().st_size for p in self.root.rglob("*") if p.is_file() and not p.is_symlink())

    @contextmanager
    def reserve(self, size):
        self.ensure()
        # Rendering can hold this cross-process lock for minutes. API requests
        # must fail immediately rather than consume DB connections while waiting.
        with open(self.root / ".quota-lock", "a+b") as lock:
            locked = fallback = False
            try:
                if os.name == "nt":
                    import msvcrt
                    if not lock.seek(0, 2):
                        lock.write(b"0"); lock.flush()
                    lock.seek(0)
                    msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
                    locked = True
                else:
                    import fcntl
                    fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    locked = True
            except OSError as exc:
                if exc.errno in {errno.EACCES, errno.EAGAIN, errno.EDEADLK}:
                    raise MediaStorageBusy("媒体存储繁忙，正在处理素材，请稍后重试") from None
                if os.name == "nt" or exc.errno not in LOCK_UNSUPPORTED:
                    raise
                # Preserve prompt API failures when FUSE cannot provide a process lock.
                if not _FALLBACK_LOCK.acquire(blocking=False):
                    raise MediaStorageBusy("媒体存储繁忙，正在处理素材，请稍后重试") from None
                fallback = True
            try:
                free = self._free_bytes()
                if size < 0 or self.usage() + size > self.limit_bytes:
                    raise MediaStorageError("媒体存储空间不足，请清理素材或提高媒体容量限制")
                if free is not None and free < size + MIN_FREE_BYTES:
                    raise MediaStorageError("媒体磁盘剩余空间不足")
                yield
            finally:
                if fallback:
                    _FALLBACK_LOCK.release()
                elif locked:
                    if os.name == "nt":
                        lock.seek(0)
                        msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
                    else:
                        fcntl.flock(lock.fileno(), fcntl.LOCK_UN)

    def path(self, asset_id, suffix):
        if suffix not in {".jpg", ".png", ".webp", ".mp4", ".part"}:
            raise MediaStorageError("媒体文件类型无效")
        return self.root / (UUID(str(asset_id)).hex + suffix)

    def resolve(self, key):
        path = (self.root / key).resolve()
        if path.parent != self.root or path.is_symlink():
            raise MediaStorageError("媒体文件路径无效")
        return path


def validate_material(path, content_type=None):
    from PIL import Image, UnidentifiedImageError
    if Path(path).stat().st_size > MAX_FILE_BYTES:
        raise MediaStorageError("单个素材不能超过 50MB")
    Image.MAX_IMAGE_PIXELS = 24_000_000
    try:
        if content_type in {"image/jpeg", "image/png", "image/webp"} or content_type is None:
            with Image.open(path) as image:
                if image.format not in {"JPEG", "PNG", "WEBP"} or getattr(image, "n_frames", 1) != 1:
                    raise MediaStorageError("只支持静态 JPEG、PNG 或 WebP 图片")
                if min(image.size) < 64 or max(image.size) > 12000 or image.width * image.height > 24_000_000:
                    raise MediaStorageError("图片尺寸须至少 64 像素且不超过 2400 万像素")
                image.verify()
            with Image.open(path) as image:
                image.load()
                fmt = image.format
            return {"kind": "image", "suffix": {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp"}[fmt],
                    "content_type": {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp"}[fmt]}
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError, Image.DecompressionBombWarning):
        if content_type is not None:
            raise MediaStorageError("图片无法解码，请上传有效图片") from None
    if content_type not in {None, "video/mp4"}:
        raise MediaStorageError("只支持 JPEG、PNG、WebP 图片或 MP4 视频")
    from .render import probe_video
    try:
        info = probe_video(path)
    except (OSError, RuntimeError, ValueError):
        raise MediaStorageError("视频无法解码，请上传有效 MP4 视频") from None
    if not (0.1 <= info["duration"] <= 120) or max(info["width"], info["height"]) > 4096:
        raise MediaStorageError("视频应为 0.1–120 秒且分辨率不超过 4096 像素")
    if "mp4" not in info["format"]:
        raise MediaStorageError("只支持 MP4 视频")
    return {"kind": "video", "suffix": ".mp4", "content_type": "video/mp4"}


def safe_remote_address(url):
    try:
        parsed = urlsplit(url)
        if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
                or parsed.port not in (None, 443) or parsed.fragment or len(url) > 8192):
            raise MediaStorageError("生成结果不是安全 HTTPS 地址")
        addresses = socket.getaddrinfo(parsed.hostname, 443, type=socket.SOCK_STREAM)
        if not addresses or any(not ipaddress.ip_address(item[4][0]).is_global for item in addresses):
            raise MediaStorageError("生成结果地址不允许访问内部网络")
        return parsed, addresses
    except (ValueError, socket.gaierror, UnicodeError):
        raise MediaStorageError("生成结果地址无效或无法解析") from None


class _PinnedHTTPS(http.client.HTTPSConnection):
    def __init__(self, hostname, address):
        super().__init__(hostname, 443, timeout=20, context=ssl.create_default_context())
        self.address = address

    def connect(self):
        # Resolve once, connect to that exact public IP, verify TLS against hostname.
        raw = socket.create_connection(self.address, self.timeout)
        try:
            self.sock = self._context.wrap_socket(raw, server_hostname=self.host)
        except Exception:
            raw.close()
            raise


def download_remote(url, destination, *, limit=MAX_FILE_BYTES):
    started = time.monotonic()
    try:
        for _ in range(4):
            parsed, addresses = safe_remote_address(url)
            connection = _PinnedHTTPS(parsed.hostname, addresses[0][4][:2])
            try:
                target = (parsed.path or "/") + (("?" + parsed.query) if parsed.query else "")
                connection.request("GET", target, headers={"Accept": "image/*,video/mp4", "User-Agent": "Zaozhanggui-Media/1"})
                response = connection.getresponse()
                if response.status in {301, 302, 303, 307, 308}:
                    location = response.getheader("Location")
                    if not location:
                        raise MediaStorageError("生成结果跳转地址无效")
                    url = urljoin(url, location)
                    continue
                if response.status != 200:
                    raise MediaStorageError("暂时无法下载生成结果，请稍后重试")
                size = response.getheader("Content-Length")
                if size and (not size.isdigit() or int(size) > limit):
                    raise MediaStorageError("生成结果超过文件大小限制")
                total = 0
                with open(destination, "wb") as file:
                    while chunk := response.read(64 * 1024):
                        total += len(chunk)
                        if total > limit or time.monotonic() - started > 180:
                            raise MediaStorageError("生成结果超过下载限制")
                        file.write(chunk)
                if not total:
                    raise MediaStorageError("生成结果为空")
                return
            finally:
                connection.close()
        raise MediaStorageError("生成结果跳转次数过多")
    except Exception as exc:
        Path(destination).unlink(missing_ok=True)
        if isinstance(exc, MediaStorageError):
            raise
        raise MediaStorageError("暂时无法下载生成结果，请稍后重试") from None
