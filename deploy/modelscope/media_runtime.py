"""Prepare media storage without touching database ownership or contents."""
import os
import stat
from pathlib import Path

FALLBACK_MEDIA_DIR = "/app/media-local"


def _writable_by(path: Path, owner) -> bool:
    """Mounted directories may ignore chmod/chown; inspect their actual permissions."""
    try:
        info = path.stat()
    except OSError:
        return False
    uid, gid = owner
    mode = info.st_mode
    if info.st_uid == uid:
        return bool(mode & stat.S_IWUSR and mode & stat.S_IXUSR)
    if info.st_gid == gid:
        return bool(mode & stat.S_IWGRP and mode & stat.S_IXGRP)
    return bool(mode & stat.S_IWOTH and mode & stat.S_IXOTH)


def prepare_media_directory(environment, *, owner=None):
    path = Path(environment.get('MEDIA_STORAGE_DIR', '/mnt/workspace/zaozhanggui/media'))
    database = Path(environment.get('PGDATA', '/var/lib/postgresql/15/data')).resolve()
    if not path.is_absolute():
        raise ValueError('MEDIA_STORAGE_DIR 必须为绝对路径')
    resolved = path.resolve()
    if resolved == database or resolved in database.parents or database in resolved.parents:
        raise ValueError('MEDIA_STORAGE_DIR 不得与 PGDATA 重叠')
    if any(part.is_symlink() for part in (path, *path.parents)):
        raise ValueError('MEDIA_STORAGE_DIR 不得通过符号链接访问')
    path.mkdir(parents=True, exist_ok=True)
    if owner is not None:
        try:
            os.chown(path, *owner)
            os.chmod(path, 0o700)
        except OSError:
            pass
        if not _writable_by(path, owner):
            try:
                os.chmod(path, 0o777)
            except OSError:
                pass
        if not _writable_by(path, owner):
            fallback = Path(FALLBACK_MEDIA_DIR)
            fallback.mkdir(parents=True, exist_ok=True)
            try:
                os.chown(fallback, *owner)
                os.chmod(fallback, 0o700)
            except OSError:
                pass
            if not _writable_by(fallback, owner):
                raise ValueError('媒体挂载目录和本地备用目录均不可写')
            print(f"[startup] {path} 的 chown/chmod 在挂载卷上不生效，应用账号无法写入；"
                  f"媒体目录改用容器本地 {FALLBACK_MEDIA_DIR}，容器重建后素材与作品会丢失", flush=True)
            resolved, path = fallback.resolve(), fallback
    environment['MEDIA_STORAGE_DIR'] = str(resolved)
    return resolved
