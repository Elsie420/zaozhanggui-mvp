"""A render in another process must never make API requests wait for its lock."""
from contextlib import contextmanager
import multiprocessing
import time

import pytest

from test_business_flow import system, owner
from test_media_api import configure, photo_bytes


def _hold_quota(root, ready, release):
    from app.media.storage import Storage
    with Storage(root, 2048 * 1024 * 1024).reserve(0):
        ready.set()
        release.wait(10)


@contextmanager
def held_quota(root):
    context = multiprocessing.get_context("spawn")
    ready, release = context.Event(), context.Event()
    process = context.Process(target=_hold_quota, args=(str(root), ready, release))
    process.start()
    try:
        assert ready.wait(10), "quota holder did not become ready"
        yield
    finally:
        release.set()
        process.join(timeout=3)
        if process.is_alive():
            process.terminate()
            process.join(timeout=3)


def test_cross_process_lock_makes_status_and_preflight_return_promptly(tmp_path, monkeypatch):
    from app.config import Settings
    from app.media import health
    from app.media.storage import MediaStorageError, Storage
    settings = Settings(_env_file=None, media_enabled=True, media_api_key="test-key", media_storage_dir=tmp_path)
    health.write_heartbeat(tmp_path)
    monkeypatch.setattr("app.media.render.find_font", lambda: "available")
    monkeypatch.setattr(health.shutil, "which", lambda name: name)
    with held_quota(tmp_path):
        started = time.monotonic()
        with pytest.raises(MediaStorageError, match="繁忙"):
            with Storage(tmp_path, 2048 * 1024 * 1024).reserve(0):
                pass
        assert time.monotonic() - started < 2
        started = time.monotonic()
        result = health.status(settings)
        assert time.monotonic() - started < 2
        assert not result["image_ready"] and not result["video_ready"]
        assert "繁忙" in result["message"]
        started = time.monotonic()
        with pytest.raises(MediaStorageError, match="繁忙"):
            health.preflight(settings, "image", generate=True)
        assert time.monotonic() - started < 2


def test_cross_process_lock_makes_status_and_upload_api_return_promptly(system, tmp_path):
    _, _, client = configure(system, tmp_path)
    headers = owner(client)
    with held_quota(tmp_path):
        started = time.monotonic()
        response = client.get("/api/v1/media/status")
        assert time.monotonic() - started < 2
        assert response.status_code == 200 and "繁忙" in response.text
        started = time.monotonic()
        response = client.post("/api/v1/media/assets", headers=headers, files={"file": ("dish.jpg", photo_bytes(), "image/jpeg")})
        assert time.monotonic() - started < 2
        assert response.status_code == 409 and "繁忙" in response.text
    assert not list(tmp_path.glob("*.part"))
