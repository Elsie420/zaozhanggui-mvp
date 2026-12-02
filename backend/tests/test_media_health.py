import time

import pytest


def test_storage_refuses_database_overlap_before_creating_paths(tmp_path, monkeypatch):
    from app.media.storage import Storage, MediaStorageError
    database = tmp_path / "postgres" / "data"
    monkeypatch.setenv("PGDATA", str(database))
    with pytest.raises(MediaStorageError):
        Storage(database / "media", 1024).ensure()
    assert not database.exists()
    with pytest.raises(MediaStorageError):
        Storage(database.parent, 1024).ensure()
    assert not database.parent.exists()


def test_storage_refuses_relative_path():
    from app.media.storage import Storage, MediaStorageError
    with pytest.raises(MediaStorageError):
        Storage("relative-media", 1024).ensure()


def test_stale_worker_is_unready(tmp_path):
    from app.media.health import worker_ready, write_heartbeat
    assert not worker_ready(tmp_path)
    write_heartbeat(tmp_path)
    assert worker_ready(tmp_path)
    path = tmp_path / ".worker-heartbeat"
    import os
    os.utime(path, (time.time() - 50, time.time() - 50))
    assert not worker_ready(tmp_path)
