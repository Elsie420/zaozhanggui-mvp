"""End-to-end contracts against PostgreSQL; every test owns an isolated schema."""
import os
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import sessionmaker

from app.config import Settings
from app.models import (AuthSession, CostVersion, DailyReport, Membership, PlatformOrder,
                        PlatformProduct, SourceScope, TaskRow, User)
from app.security import hash_password, verify_password
from app.services.bootstrap import initialize
from app.runtime.executor import process_one
from app.main import create_app


@pytest.fixture
def system():
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL required")
    base = create_engine(url)
    schema = "business_test_" + uuid4().hex
    with base.begin() as conn:
        conn.execute(text(f'CREATE SCHEMA "{schema}"'))
    engine = create_engine(url, connect_args={"options": f"-csearch_path={schema}"})
    sessions = sessionmaker(engine, expire_on_commit=False, autoflush=False)
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    config.set_main_option("script_location", str(Path(__file__).parents[1] / "alembic"))
    with engine.connect() as conn:
        config.attributes["connection"] = conn
        command.upgrade(config, "head")
    settings = Settings(_env_file=None, database_url=url, app_env="test", app_public_origin="http://testserver",
                        session_secret="isolated-test-session-secret-32-chars", bootstrap_owner_login="owner",
                        bootstrap_owner_password="owner123", bootstrap_admin_login="admin",
                        bootstrap_admin_password="admin123", demo_only=True)
    initialize(sessions, settings)
    client = TestClient(create_app(session_factory=sessions, settings=settings))
    try:
        yield sessions, settings, client
    finally:
        client.close()
        engine.dispose()
        with base.begin() as conn:
            conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        base.dispose()


def owner(client):
    response = client.post("/api/v1/auth/login", headers={"Origin": "http://testserver"},
                           json={"login_name": "owner", "password": "owner123"})
    assert response.status_code == 200, response.text
    assert response.json()["role"] == "OWNER"
    return {"Origin": "http://testserver", "X-CSRF-Token": response.json()["csrf_token"], "Idempotency-Key": str(uuid4())}


def admin(client):
    response = client.post("/api/v1/auth/login", headers={"Origin": "http://testserver"},
                           json={"login_name": "admin", "password": "admin123"})
    assert response.status_code == 200, response.text
    assert response.json()["role"] == "ADMIN"
    assert response.json()["store"] is None
    return {"Origin": "http://testserver", "X-CSRF-Token": response.json()["csrf_token"]}


def test_bootstrap_provisions_separate_admin_and_owner_accounts_idempotently(system):
    sessions, settings, _ = system
    with sessions() as session:
        owner_user = session.scalar(select(User).where(User.login_name == "owner"))
        admin_user = session.scalar(select(User).where(User.login_name == "admin"))
        assert owner_user.system_role == "NONE"
        assert admin_user.system_role == "ADMIN"
        assert verify_password("owner123", owner_user.password_hash)
        assert verify_password("admin123", admin_user.password_hash)
        assert session.scalar(select(Membership).where(Membership.user_id == owner_user.id)) is not None
        assert session.scalar(select(Membership).where(Membership.user_id == admin_user.id)) is None


def test_bootstrap_applies_configured_owner_password_without_changing_owner_scope(system):
    sessions, settings, _ = system
    with sessions.begin() as session:
        owner_user = session.scalar(select(User).where(User.login_name == "owner"))
        membership = session.scalar(select(Membership).where(Membership.user_id == owner_user.id))
        owner_id, membership_id, store_id, tenant_id = owner_user.id, membership.id, membership.store_id, membership.tenant_id
        owner_user.password_hash = hash_password("legacy-owner-password")

    initialize(sessions, settings)

    with sessions() as session:
        owner_user = session.get(User, owner_id)
        membership = session.get(Membership, membership_id)
        assert verify_password("owner123", owner_user.password_hash)
        assert not verify_password("legacy-owner-password", owner_user.password_hash)
        assert (membership.store_id, membership.tenant_id) == (store_id, tenant_id)
        admin_user = session.scalar(select(User).where(User.login_name == "admin"))
        old_owner_hash, old_admin_hash = owner_user.password_hash, admin_user.password_hash

    initialize(sessions, settings)

    with sessions() as session:
        owner_user = session.scalar(select(User).where(User.login_name == "owner"))
        admin_user = session.scalar(select(User).where(User.login_name == "admin"))
        assert owner_user.password_hash == old_owner_hash
        assert admin_user.password_hash == old_admin_hash
        assert session.scalar(select(Membership).where(Membership.user_id == admin_user.id)) is None


def test_admin_status_session_cannot_read_owner_business_apis(system):
    _, _, client = system
    headers = admin(client)

    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200
    assert me.json()["role"] == "ADMIN"
    assert me.json()["store"] is None

    status = client.get("/api/v1/admin/status")
    assert status.status_code == 200, status.text
    assert set(status.json()) == {"status", "database", "migration", "worker", "demo_only"}
    assert "secret" not in status.text.lower()
    assert "password" not in status.text.lower()

    assert client.get("/api/v1/products").status_code == 403
    assert client.get("/api/v1/connection").status_code == 403
    assert client.post("/api/v1/connection/check", headers=headers).status_code == 403

    assert client.post("/api/v1/auth/logout", headers=headers).status_code == 204
    owner(client)
    assert client.get("/api/v1/admin/status").status_code == 403


def drain(sessions, settings):
    for _ in range(10):
        if not process_one(sessions, settings, raise_errors=True):
            return
    pytest.fail("queue did not drain")


def test_authenticated_mock_report_to_confirmed_export(system):
    sessions, settings, client = system
    assert client.get("/api/v1/products").status_code == 401
    headers = owner(client)
    drain(sessions, settings)
    report = client.get("/api/v1/reports/latest").json()
    assert report["metrics"]["paid_sales_fen"]["value"] == 31600
    assert report["metrics"]["paid_order_count"]["value"] == 6
    assert report["metrics"]["effective_verification_amount_fen"]["value"] == 21400
    assert report["metrics"]["refund_amount"]["value"] is None
    products = client.get("/api/v1/products").json()
    product = next(p for p in products if p["cost"]["reference_price_fen"] == 3800)
    response = client.post(f'/api/v1/products/{product["id"]}/propose', json={}, headers=headers)
    assert response.status_code == 202, response.text
    drain(sessions, settings)
    task = client.get("/api/v1/tasks/" + response.json()["task_id"]).json()
    assert task["status"] == "succeeded", task
    draft = client.get("/api/v1/drafts/" + task["result"]["draft_id"]).json()
    for price, expected in ((3900, 409), (4000, 200)):
        edit = client.put(f'/api/v1/drafts/{draft["id"]}', headers={**headers,"Idempotency-Key":str(uuid4())}, json={"expected_version":draft["version"],"title":draft["content"]["title"],"description":draft["content"]["description"],"price_fen":price})
        assert edit.status_code == 200, edit.text
        draft = edit.json()
        confirm = client.post(f'/api/v1/drafts/{draft["id"]}/confirm', headers={**headers,"Idempotency-Key":str(uuid4())}, json={"expected_version":draft["version"],"content_hash":draft["content_hash"]})
        assert confirm.status_code == expected, confirm.text
    result = client.post(f'/api/v1/drafts/{draft["id"]}/exports', headers={**headers,"Idempotency-Key":str(uuid4())}, json={"expected_version":draft["version"]})
    assert result.status_code == 200, result.text
    download = client.get(result.json()["download_url"])
    assert "尚未发布" in download.text and "40.00" in download.text
    assert "MOCK" in download.text and "模拟数据" in download.text
    # Editing input invalidates the confirmation even if the old price is valid.
    changed = {**product["package_input"],"packaging_cost_fen":300}
    changed.pop("id",None); changed.pop("input_version",None)
    changed.pop("source",None); changed.pop("confirmed_at",None)
    result = client.put(f'/api/v1/products/{product["id"]}/input', headers=headers, json=changed)
    assert result.status_code == 200, result.text
    assert client.post(f'/api/v1/drafts/{draft["id"]}/exports', headers={**headers,"Idempotency-Key":str(uuid4())}, json={"expected_version":draft["version"]}).status_code == 409
    initialize(sessions, settings)
    assert client.get("/api/v1/products").json()[0]["package_input"]


def test_empty_store_reset_idempotency_and_source_isolation(system):
    sessions, settings, client = system
    headers = owner(client)
    drain(sessions, settings)
    old = client.get("/api/v1/reports/latest").json()
    connection = client.get("/api/v1/connection").json()
    payload = {"scenario":"empty-store","expected_mode_version":connection["mode_version"]}
    a = client.post("/api/v1/connection/demo",json=payload,headers=headers)
    b = client.post("/api/v1/connection/demo",json=payload,headers=headers)
    assert a.status_code == b.status_code == 202
    assert a.json()["task_id"] == b.json()["task_id"]
    drain(sessions, settings)
    report = client.get("/api/v1/reports/latest").json()
    assert report["metrics"]["paid_order_count"]["value"] == 0
    assert report["source_scope_id"] != old["source_scope_id"]
    assert client.get(f'/api/v1/reports/{old["id"]}/evidence').status_code == 404
    initialize(sessions, settings)
    drain(sessions, settings)
    assert client.get("/api/v1/products").json() == []


def test_csrf_live_gate_and_legacy_anonymous_route(system):
    sessions, settings, client = system
    headers = owner(client)
    assert client.post("/api/v1/reports/sync",json={},headers={"Origin":"http://testserver"}).status_code == 403
    assert client.post("/api/v1/reports/sync",json={},headers={**headers,"Origin":"http://testserver.evil"}).status_code == 403
    connection = client.get("/api/v1/connection").json()
    result = client.post("/api/v1/connection/mode",json={"target_mode":"LIVE","expected_mode_version":connection["mode_version"]},headers=headers)
    assert result.status_code == 409
    assert "演示模式" in result.text
    assert client.post("/api/v1/tasks",json={"goal":"anything"}).status_code in (404,405)
