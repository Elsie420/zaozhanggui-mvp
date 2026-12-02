"""Real PostgreSQL: owner-only media operates without platform/source selection."""
from io import BytesIO
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import select, func

from test_business_flow import system, owner, admin
from test_migrations import pg, seed_scope


def test_media_models_are_registered_and_separate_from_business_tasks():
    from app.db import Base
    assert {"media_works", "media_steps", "media_assets"} <= set(Base.metadata.tables)


def configure(system, tmp_path):
    from app.media.health import write_heartbeat
    sessions, settings, client = system
    settings.media_enabled = True
    settings.media_api_key = "test-key"
    settings.media_storage_dir = tmp_path
    write_heartbeat(tmp_path)
    return sessions, settings, client


def photo_bytes():
    from PIL import Image
    data = BytesIO()
    Image.new("RGB", (100, 100), "red").save(data, "JPEG")
    return data.getvalue()


def test_disabled_status_auth_csrf_and_admin_isolation(system):
    _, _, client = system
    assert client.get("/api/v1/media/status").status_code == 401
    headers = owner(client)
    response = client.get("/api/v1/media/status")
    assert response.status_code == 200 and response.json()["enabled"] is False
    assert client.post("/api/v1/media/works", json={"kind": "image", "title": "午餐"}).status_code == 403
    response = client.post("/api/v1/media/works", headers=headers, json={"kind": "image", "title": "午餐"})
    assert response.status_code == 409
    admin(client)
    assert client.get("/api/v1/media/status").status_code == 403


def test_upload_create_idempotency_scope_and_no_business_tasks(system, tmp_path):
    from app.media.models import MediaWork, MediaAsset
    from app.models import TaskRow
    sessions, settings, client = configure(system, tmp_path)
    headers = owner(client)
    with sessions() as session:
        before = session.scalar(select(func.count()).select_from(TaskRow))
    upload = client.post("/api/v1/media/assets", headers=headers, files={"file": ("dish.jpg", photo_bytes(), "image/jpeg")})
    assert upload.status_code == 200, upload.text
    assert client.post("/api/v1/media/assets", headers=headers, files={"file": ("dish.jpg", photo_bytes(), "image/jpeg")}).json()["id"] == upload.json()["id"]
    asset = upload.json()
    assert client.get(asset["url"]).status_code == 200
    payload = {"kind": "image", "title": "午餐", "selling_points": "现做", "price_text": "38元", "assets": [{"asset_id": asset["id"], "tag": "dish"}], "allow_ai": True}
    headers["Idempotency-Key"] = str(uuid4())
    first = client.post("/api/v1/media/works", headers=headers, json=payload)
    second = client.post("/api/v1/media/works", headers=headers, json=payload)
    assert first.status_code == second.status_code == 202, first.text
    assert first.json()["id"] == second.json()["id"] and first.json()["status"] == "queued"
    assert client.post("/api/v1/media/works", headers=headers, json={**payload, "title": "别的"}).status_code == 409
    with sessions() as session:
        assert session.scalar(select(func.count()).select_from(TaskRow)) == before
        assert session.scalar(select(func.count()).select_from(MediaWork)) == 1
        assert session.scalar(select(func.count()).select_from(MediaAsset)) == 1
    with sessions.begin() as session:
        from app.models import AuthSession, Membership, Store, Tenant, User
        from app.security import hash_password
        from app.services.common import now
        tenant, store, user, member = (uuid4() for _ in range(4))
        session.add(Tenant(id=tenant, name="其他租户")); session.flush()
        session.add(Store(id=store, tenant_id=tenant, name="其他店", timezone="Asia/Shanghai", status="ACTIVE"))
        session.add(User(id=user, login_name="other-media", display_name="其他老板", password_hash=hash_password("other123"), system_role="NONE", status="ACTIVE", password_changed_at=now())); session.flush()
        session.add(Membership(id=member, tenant_id=tenant, store_id=store, user_id=user, role="OWNER", status="ACTIVE"))
    client.post("/api/v1/auth/login", headers={"Origin": "http://testserver"}, json={"login_name": "other-media", "password": "other123"})
    assert client.get(asset["url"]).status_code == 404
    assert client.get("/api/v1/media/works/" + first.json()["id"]).status_code == 404
    assert client.get("/api/v1/media/works").json() == []


def test_worker_missing_rejects_new_tasks_and_large_standard_requests_stay_blocked(system, tmp_path):
    _, settings, client = configure(system, tmp_path)
    (tmp_path / ".worker-heartbeat").unlink()
    headers = owner(client)
    status = client.get("/api/v1/media/status").json()
    assert not status["image_ready"] and not status["video_ready"]
    result = client.post("/api/v1/media/works", headers=headers, json={"kind": "image", "title": "午餐"})
    assert result.status_code == 409 and "Worker" in result.text
    assert client.post("/api/v1/auth/login", content=b"x" * 140000).status_code == 413


def test_upload_rejects_forged_files_and_requires_idempotency(system, tmp_path):
    _, _, client = configure(system, tmp_path)
    headers = owner(client)
    assert client.post("/api/v1/media/assets", headers=headers, files={"file": ("fake.jpg", b"fake", "image/jpeg")}).status_code == 422
    headers.pop("Idempotency-Key")
    assert client.post("/api/v1/media/assets", headers=headers, files={"file": ("dish.jpg", photo_bytes(), "image/jpeg")}).status_code == 400


def test_media_intent_does_not_expire_or_depend_on_worker_after_acceptance(system, tmp_path):
    from datetime import timedelta
    from app.models import IdempotencyKey
    sessions, _, client = configure(system, tmp_path)
    headers = owner(client)
    payload = {"kind": "image", "title": "午餐"}
    first = client.post("/api/v1/media/works", headers=headers, json=payload)
    assert first.status_code == 202
    with sessions.begin() as session:
        key = session.scalar(select(IdempotencyKey).where(IdempotencyKey.route_key == "media/works"))
        key.created_at -= timedelta(days=10)
        key.expires_at -= timedelta(days=8)
    (tmp_path / ".worker-heartbeat").unlink()
    assert client.post("/api/v1/media/works", headers=headers, json=payload).json()["id"] == first.json()["id"]


def test_per_work_materials_cannot_exceed_two_hundred_mb(system, tmp_path):
    from app.media.models import MediaAsset
    sessions, _, client = configure(system, tmp_path)
    headers = owner(client)
    upload = client.post("/api/v1/media/assets", headers=headers, files={"file": ("dish.jpg", photo_bytes(), "image/jpeg")}).json()
    ids = [upload["id"]]
    with sessions.begin() as session:
        asset = session.get(MediaAsset, upload["id"])
        asset.size_bytes = 50 * 1024 * 1024
        for _ in range(4):
            new = MediaAsset(id=uuid4(), tenant_id=asset.tenant_id, store_id=asset.store_id, kind="image", filename="dish.jpg", storage_key=uuid4().hex + ".jpg",
                             content_type="image/jpeg", size_bytes=50*1024*1024, sha256="a"*64, role="upload")
            session.add(new); ids.append(str(new.id))
    result = client.post("/api/v1/media/works", headers={**headers, "Idempotency-Key": str(uuid4())},
                         json={"kind": "video", "title": "午餐", "allow_ai": False, "assets": [{"asset_id": value, "tag": "dish"} for value in ids]})
    assert result.status_code == 422 and "200MB" in result.text


def test_copy_layout_is_checked_before_create_and_rerender_queueing(system, tmp_path):
    from app.media.models import MediaStep, MediaWork
    sessions, _, client = configure(system, tmp_path)
    headers = owner(client)
    invalid = {"title": "午餐", "selling_points": "\n".join(["鲜"] * 50), "price_text": "38元"}
    response = client.post("/api/v1/media/works", headers=headers, json={"kind": "image", **invalid})
    assert response.status_code == 422 and "文案" in response.text
    with sessions() as session:
        assert session.scalar(select(func.count()).select_from(MediaWork)) == 0
        assert session.scalar(select(func.count()).select_from(MediaStep)) == 0
    headers["Idempotency-Key"] = str(uuid4())
    created = client.post("/api/v1/media/works", headers=headers, json={"kind": "image", "title": "原文案"})
    assert created.status_code == 202, created.text
    work_id = created.json()["id"]
    with sessions.begin() as session:
        session.get(MediaWork, work_id).status = "succeeded"
    headers["Idempotency-Key"] = str(uuid4())
    response = client.post(f"/api/v1/media/works/{work_id}/render", headers=headers, json=invalid)
    assert response.status_code == 422 and "文案" in response.text
    with sessions() as session:
        row = session.get(MediaWork, work_id)
        assert row.status == "succeeded" and row.title == "原文案"
        assert session.scalar(select(func.count()).select_from(MediaStep)) == 0


def test_deleted_creative_memory_cannot_be_restored_by_stale_save_or_leak_through_work(system, tmp_path):
    from app.media.models import MediaWork
    sessions, _, client = configure(system, tmp_path)
    headers = owner(client)
    memory = {"expected_version": 0, "preferences": {"mode": "promo"}, "notes": "不出现人物正脸"}
    saved = client.put("/api/v1/media/preferences", headers=headers, json=memory)
    assert saved.status_code == 200 and saved.json()["saved"]
    uploaded = client.post("/api/v1/media/assets", headers=headers,
                          files={"file": ("dish.jpg", photo_bytes(), "image/jpeg")}).json()
    created = client.post("/api/v1/media/works", headers={**headers, "Idempotency-Key": str(uuid4())},
                          json={"kind": "video", "title": "今日招牌", "allow_ai": True,
                                "assets": [{"asset_id": uploaded["id"], "tag": "dish"}],
                                "editing": {"remember_preferences": False}})
    assert created.status_code == 202, created.text
    work_id = created.json()["id"]
    with sessions.begin() as session:
        row = session.get(MediaWork, work_id)
        assert not row.allow_ai and "memory_notes" not in row.editing
        row.editing = {**row.editing, "memory_notes": "旧版快照",
                       "steps": {"planner": {"status": "succeeded", "result": {"private": "detail"}}}}
    public = client.get(f"/api/v1/media/works/{work_id}").json()["editing"]
    assert "steps" not in public and "memory_notes" not in public
    cleared = client.delete("/api/v1/media/preferences?version=1", headers=headers)
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["version"] == 2 and not cleared.json()["saved"] and not cleared.json()["notes"]
    assert client.put("/api/v1/media/preferences", headers=headers, json={**memory, "expected_version": 1}).status_code == 409
    with sessions() as session:
        assert "memory_notes" not in session.get(MediaWork, work_id).editing
