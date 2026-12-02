"""Deployment behavior for the iframe proxy and object-storage mounts."""
import errno
import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from starlette.requests import Request

from app.config import Settings
from app.identity import session_token
from app.main import create_app
from app.media import storage


def runtime_module(filename):
    path = Path(__file__).parents[2] / "deploy" / "modelscope" / filename
    spec = importlib.util.spec_from_file_location("test_" + path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("headers,expected", [
    ({"x-zzg-ctx": "custom", "authorization": "Bearer bearer", "cookie": "zzg_session=cookie"}, ("custom", "header")),
    ({"authorization": "bEaReR bearer", "cookie": "zzg_session=cookie"}, ("bearer", "bearer")),
    ({"authorization": "Bearer ", "cookie": "zzg_session=cookie"}, ("cookie", "cookie")),
    ({}, (None, "none")),
])
def test_proxy_session_transport_precedence(headers, expected):
    request = Request({"type": "http", "headers": [(key.encode(), value.encode()) for key, value in headers.items()]})
    assert session_token(request) == expected


def test_iframe_security_headers_allow_modelscope():
    client = TestClient(create_app(settings=Settings(_env_file=None)))
    response = client.get("/health/live")
    assert response.status_code == 200
    assert "x-frame-options" not in response.headers
    assert response.headers["content-security-policy"] == (
        "frame-ancestors 'self' https://modelscope.cn https://*.modelscope.cn https://*.ms.show")


@pytest.mark.parametrize("configured", [None, "/mnt/workspace", "/mnt/workspace/zaozhanggui/postgresql/15/data"])
def test_object_mount_pgdata_resolves_to_local(configured, tmp_path, monkeypatch):
    runtime = runtime_module("runtime.py")
    monkeypatch.setattr(runtime, "DEFAULT_PGDATA", str(tmp_path / "local-pgdata"))
    monkeypatch.delenv("PGDATA", raising=False)
    if configured is not None:
        monkeypatch.setenv("PGDATA", configured)
    assert runtime.resolve_pgdata() == Path(runtime.DEFAULT_PGDATA)


def test_pgdata_rejects_relative_or_symlink_paths(tmp_path, monkeypatch):
    runtime = runtime_module("runtime.py")
    monkeypatch.setenv("PGDATA", "relative/database")
    with pytest.raises(ValueError, match="PGDATA"):
        runtime.resolve_pgdata()
    target = tmp_path / "actual"
    target.mkdir()
    alias = tmp_path / "alias"
    alias.symlink_to(target, target_is_directory=True)
    monkeypatch.setenv("PGDATA", str(alias / "data"))
    with pytest.raises(ValueError, match="PGDATA"):
        runtime.resolve_pgdata()


@pytest.mark.parametrize("failed_stat", [False, True])
def test_unknown_mount_capacity_keeps_application_quota(tmp_path, monkeypatch, failed_stat):
    def disk_usage(_):
        if failed_stat:
            raise OSError(errno.ENOTSUP, "not supported")
        return SimpleNamespace(free=0)

    monkeypatch.setattr(storage.shutil, "disk_usage", disk_usage)
    target = storage.Storage(tmp_path / "media", 10)
    target.ensure()
    (target.root / "asset").write_bytes(b"12345678")
    with target.reserve(2):
        pass
    with pytest.raises(storage.MediaStorageError, match="容量限制"):
        with target.reserve(3):
            pass


def test_unsupported_flock_fallback_is_nonblocking_and_released(tmp_path, monkeypatch):
    import fcntl

    def unsupported(*_):
        raise OSError(errno.ENOTSUP, "mount does not support flock")

    monkeypatch.setattr(fcntl, "flock", unsupported)
    target = storage.Storage(tmp_path / "media", 1024)
    with target.reserve(0):
        with pytest.raises(storage.MediaStorageBusy):
            with target.reserve(0):
                pass
    with target.reserve(0):
        pass


def test_mount_permission_fallback_updates_worker_environment(tmp_path, monkeypatch):
    runtime = runtime_module("media_runtime.py")
    fallback = tmp_path / "local-media"
    monkeypatch.setattr(runtime, "FALLBACK_MEDIA_DIR", str(fallback))
    monkeypatch.setattr(runtime.os, "chown", lambda *_: None)
    monkeypatch.setattr(runtime.os, "chmod", lambda *_: None)
    monkeypatch.setattr(runtime, "_writable_by", lambda path, _: path == fallback)
    environment = {"MEDIA_STORAGE_DIR": str(tmp_path / "mount"), "PGDATA": str(tmp_path / "pgdata")}
    assert runtime.prepare_media_directory(environment, owner=(12345, 12345)) == fallback
    assert environment["MEDIA_STORAGE_DIR"] == str(fallback)


def test_unusable_mount_and_fallback_fail_startup(tmp_path, monkeypatch):
    runtime = runtime_module("media_runtime.py")
    monkeypatch.setattr(runtime, "FALLBACK_MEDIA_DIR", str(tmp_path / "local-media"))
    monkeypatch.setattr(runtime.os, "chown", lambda *_: None)
    monkeypatch.setattr(runtime.os, "chmod", lambda *_: None)
    monkeypatch.setattr(runtime, "_writable_by", lambda *_: False)
    environment = {"MEDIA_STORAGE_DIR": str(tmp_path / "mount"), "PGDATA": str(tmp_path / "pgdata")}
    with pytest.raises(ValueError, match="均不可写"):
        runtime.prepare_media_directory(environment, owner=(12345, 12345))
