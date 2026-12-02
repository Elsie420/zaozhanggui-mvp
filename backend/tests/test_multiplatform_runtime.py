"""Real PostgreSQL persistence and active-source fusion contracts."""
from uuid import uuid4

from sqlalchemy import func, select

from test_business_flow import system, owner, drain
from app.models import (DailyReport, PlatformConnection, PlatformProduct, SourceScope,
                        SyncBatch, ToolInvocation, VerificationRecord)
from app.services.bootstrap import initialize

PLATFORMS = {"DOUYIN_LIFE", "MEITUAN_CATERING", "TAOBAO_SHANGOU_INSTORE"}


def test_three_platform_mocks_are_persisted_and_fused(system):
    sessions, settings, client = system
    owner(client)
    drain(sessions, settings)
    connections = client.get("/api/v1/connections").json()
    assert {c["platform"] for c in connections} == PLATFORMS
    sources = {c["platform"]: c["active_source"]["id"] for c in connections}
    with sessions() as session:
        assert session.scalar(select(func.count()).select_from(DailyReport)) == 3
        for platform, source_id in sources.items():
            from uuid import UUID
            source_id = UUID(source_id)
            assert session.scalar(select(func.count()).select_from(PlatformProduct).where(PlatformProduct.source_scope_id == source_id)) > 0
            batch = session.scalar(select(SyncBatch).where(SyncBatch.source_scope_id == source_id))
            assert batch.contract_version == session.get(SourceScope, source_id).contract_version
            assert batch.coverage["mock_seed"]["state"] == "COMPLETE"
            assert session.scalar(select(func.count()).select_from(ToolInvocation).where(ToolInvocation.source_scope_id == source_id)) > 0
    response = client.get("/api/v1/reports/latest?platform=ALL&mode=MOCK")
    assert response.status_code == 200, response.text
    fused = response.json()
    assert fused["platform"] == "ALL" and fused["as_of"] is None
    assert {r["platform"] for r in fused["platform_breakdown"]} == PLATFORMS
    assert fused["metrics"]["paid_sales_fen"]["value"] == 31600
    assert fused["metrics"]["paid_sales_fen"]["quality"] == "PARTIAL"
    for report in fused["platform_breakdown"]:
        evidence_response = client.get(f'/api/v1/reports/{report["id"]}/evidence')
        assert evidence_response.status_code == 200
        if report["platform"] == "TAOBAO_SHANGOU_INSTORE":
            evidence = evidence_response.json()
            assert len(evidence["bills"]) == 3
            assert evidence["coverage"]["bills"]["quality"] == "PARTIAL"
            assert all(len(row["ticket_digest"]) == 64 for row in evidence["bills"])
            assert "MOCK-TICKET-" not in evidence_response.text
    assert client.get("/api/v1/reports/latest?platform=ALL&mode=LIVE").json() is None
    products = client.get("/api/v1/products?platform=ALL&mode=MOCK").json()
    assert {p["platform"] for p in products} == PLATFORMS
    assert all(p["support_status"] == "UNSUPPORTED" for p in products if p["platform"] != "DOUYIN_LIFE")
    taobao = next(r for r in fused["platform_breakdown"] if r["platform"] == "TAOBAO_SHANGOU_INSTORE")
    assert taobao["quality"] == "PARTIAL"
    assert taobao["metrics"]["paid_sales_fen"]["value"] is None
    assert taobao["metrics"]["paid_sales_fen"]["quality"] == "UNAVAILABLE"


def test_repeat_sync_deduplicates_facts_and_uses_latest_revision(system):
    sessions, settings, client = system
    headers = owner(client)
    drain(sessions, settings)
    with sessions() as session:
        counts = [session.scalar(select(func.count()).select_from(m)) for m in (PlatformProduct, VerificationRecord)]
    for platform in sorted(PLATFORMS):
        headers["Idempotency-Key"] = str(uuid4())
        response = client.post(f"/api/v1/reports/sync?platform={platform}", json={}, headers=headers)
        assert response.status_code == 202, response.text
    drain(sessions, settings)
    with sessions() as session:
        assert counts == [session.scalar(select(func.count()).select_from(m)) for m in (PlatformProduct, VerificationRecord)]
    fused = client.get("/api/v1/reports/latest?platform=ALL&mode=MOCK").json()
    assert len(fused["platform_breakdown"]) == 3
    assert all(r["revision"] == 2 for r in fused["platform_breakdown"])
    assert fused["metrics"]["paid_sales_fen"]["value"] == 31600


def test_mock_reset_is_explicit_and_hides_old_source(system):
    sessions, settings, client = system
    owner(client)
    drain(sessions, settings)
    before = client.get("/api/v1/connections").json()
    with sessions.begin() as session:
        product = session.scalar(select(PlatformProduct).join(SourceScope, PlatformProduct.source_scope_id == SourceScope.id)
                                 .where(SourceScope.platform == "MEITUAN_CATERING"))
        product.name = "运行中修改的套餐"
    assert any(p["name"] == "运行中修改的套餐" for p in client.get("/api/v1/products?platform=MEITUAN_CATERING").json())
    initialize(sessions, settings)
    assert before == client.get("/api/v1/connections").json()
    old_report = client.get("/api/v1/reports/latest").json()
    initialize(sessions, settings, reset_mock=True)
    after = client.get("/api/v1/connections").json()
    assert all(a["active_source"]["id"] != b["active_source"]["id"] for a,b in zip(after,before))
    assert client.get(f'/api/v1/reports/{old_report["id"]}/evidence').status_code == 404
    drain(sessions, settings)
    assert len(client.get("/api/v1/reports/latest?platform=ALL&mode=MOCK").json()["platform_breakdown"]) == 3
    assert not any(p["name"] == "运行中修改的套餐" for p in client.get("/api/v1/products?platform=MEITUAN_CATERING").json())


def test_platform_validation_and_live_gate(system):
    sessions, settings, client = system
    headers = owner(client)
    assert client.get("/api/v1/connection?platform=UNKNOWN").status_code == 422
    connection = client.get("/api/v1/connection?platform=MEITUAN_CATERING").json()
    response = client.post("/api/v1/connection/mode?platform=MEITUAN_CATERING", headers=headers,
                           json={"target_mode":"LIVE", "expected_mode_version": connection["mode_version"]})
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "LIVE_NOT_READY"


def test_reset_preserves_real_source_and_real_facts(system):
    from app.models import Membership
    from app.runtime.queue import enqueue
    from app.services.common import Actor, content_hash, now
    from datetime import timedelta
    sessions, settings, client = system
    owner(client)
    drain(sessions, settings)
    with sessions.begin() as session:
        connection = session.scalar(select(PlatformConnection).where(PlatformConnection.platform == "DOUYIN_LIFE"))
        mock = session.get(SourceScope, connection.active_source_scope_id)
        live = SourceScope(id=uuid4(), tenant_id=mock.tenant_id, store_id=mock.store_id,
            connection_id=connection.id, platform=connection.platform, provider_environment="DOUYIN_PRODUCTION",
            binding_version=connection.binding_version, order_account_id="real-test",refund_account_id="real-test",
            bound_poi_id="real-poi",contract_version=mock.contract_version,identity_hash=content_hash("live-test"))
        session.add(live)
        session.flush()
        connection.active_source_scope_id = live.id
        live_id = live.id
        member = session.scalar(select(Membership).where(Membership.role == "OWNER"))
        actor = Actor(member.user_id, member.tenant_id, member.store_id, member.id, "老板")
        task = enqueue(session, actor, connection, live, "sync_store", {})
        batch = SyncBatch(id=uuid4(), tenant_id=live.tenant_id, store_id=live.store_id, source_scope_id=live.id,
            task_id=task.id, binding_version=live.binding_version, requested_from=now()-timedelta(days=1),
            requested_to=now(), status="COMPLETE",contract_version=live.contract_version,coverage={},started_at=now())
        session.add(batch)
        session.flush()
        product = PlatformProduct(id=uuid4(),tenant_id=live.tenant_id,store_id=live.store_id,source_scope_id=live.id,
            last_seen_batch_id=batch.id,observed_at=now(),normalized_hash=content_hash("real-product"),
            platform_product_id="real-product",name="真实落库套餐",support_status="UNSUPPORTED",details={})
        session.add(product)
        product_id = product.id
    initialize(sessions,settings,reset_mock=True)
    with sessions() as session:
        connection=session.scalar(select(PlatformConnection).where(PlatformConnection.platform=="DOUYIN_LIFE"))
        assert connection.active_source_scope_id == live_id
        assert session.get(SourceScope,live_id).order_account_id == "real-test"
        assert session.get(PlatformProduct,product_id).name == "真实落库套餐"
        assert session.scalar(select(func.count()).select_from(DailyReport)) == 3


def test_one_platform_failure_does_not_block_other_platforms(system, monkeypatch):
    from app.meituan import MeituanConnector
    from app.runtime.executor import process_one
    from app.models import TaskRow
    sessions, settings, client = system
    owner(client)
    def fail_platform(*args, **kwargs):
        raise OSError("simulated provider unavailable")
    monkeypatch.setattr(MeituanConnector,"fetch_snapshot",fail_platform)
    for _ in range(10):
        if not process_one(sessions,settings):
            break
    with sessions() as session:
        assert session.scalar(select(func.count()).select_from(TaskRow).where(TaskRow.status == "failed")) == 1
        assert session.scalar(select(func.count()).select_from(DailyReport)) == 2
    fused = client.get("/api/v1/reports/latest?platform=ALL&mode=MOCK").json()
    assert {r["platform"] for r in fused["platform_breakdown"]} == PLATFORMS - {"MEITUAN_CATERING"}
    assert fused["metrics"]["paid_sales_fen"]["value"] == 31600


def test_taobao_bills_persist_when_product_endpoint_is_unavailable(system, monkeypatch):
    from app.taobao_shangou import MockTransport
    from app.taobao_shangou.contracts import PRODUCTS_PATH, TaobaoError
    sessions, settings, client = system
    owner(client)
    original = MockTransport.request

    def fail_products(self, method, path, *args, **kwargs):
        if path == PRODUCTS_PATH:
            raise TaobaoError("PRODUCTS_UNAVAILABLE")
        return original(self, method, path, *args, **kwargs)

    monkeypatch.setattr(MockTransport, "request", fail_products)
    drain(sessions, settings)
    response = client.get("/api/v1/reports/latest?platform=TAOBAO_SHANGOU_INSTORE")
    assert response.status_code == 200
    report = response.json()
    assert report is not None
    assert report["quality"] == "PARTIAL"
    evidence = client.get(f'/api/v1/reports/{report["id"]}/evidence').json()
    assert len(evidence["bills"]) == 3
    assert evidence["coverage"]["products"]["quality"] == "UNAVAILABLE"
    assert report["metrics"]["paid_sales_fen"]["value"] is None
