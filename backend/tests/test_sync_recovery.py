"""Canonical facts survive replay, incomplete observations and unmapped input."""
from copy import deepcopy
from datetime import datetime, timedelta
from uuid import uuid4

from sqlalchemy import select

from app.douyin import DouyinConnector, MockTransport, fixture_context
from app.models import OrderItem, PlatformOrder, SourceScope, TaskRow
from app.runtime.queue import claim, register_worker
from app.services.sync import begin_batch, complete_sync, persist_endpoint
from test_business_flow import system, owner, drain


def snapshot_for(settings):
    context = fixture_context()
    return DouyinConnector(MockTransport(fixtures_dir=settings.fixtures_dir)).fetch_snapshot(
        context["account_id"], context["poi_id"], datetime.fromisoformat(context["business_date"]).date(),
        datetime.fromisoformat(context["as_of"]))


def sync_lease(sessions, client, headers, snapshot):
    response = client.post("/api/v1/reports/sync", json={}, headers={**headers,"Idempotency-Key":str(uuid4())})
    assert response.status_code == 202, response.text
    with sessions.begin() as session:
        lease = claim(session, register_worker(session), response.json()["task_id"])
        batch = begin_batch(session, lease, datetime.fromisoformat(snapshot["business_date"]).date(), datetime.fromisoformat(snapshot["as_of"]))
    return lease, batch


def test_stale_order_cannot_change_children_or_report(system):
    sessions, settings, client = system
    headers = owner(client)
    drain(sessions, settings)
    snapshot = snapshot_for(settings)
    incoming = next(r for r in snapshot["orders"] if r["status_raw"] in {1,200,201})
    with sessions() as session:
        row = session.scalar(select(PlatformOrder).where(PlatformOrder.platform_order_id == incoming["platform_order_id"]))
        old_price = row.paid_amount_fen
        child = session.scalar(select(OrderItem).where(OrderItem.order_id == row.id))
        old_quantity, child_id = child.quantity, child.id
    older = (datetime.fromisoformat(incoming["platform_updated_at"]) - timedelta(seconds=1)).isoformat()
    incoming.update(platform_updated_at=older, updated_at_platform=older, paid_amount_fen=999999)
    incoming["products"][0]["quantity"] = 9
    lease, batch = sync_lease(sessions, client, headers, snapshot)
    with sessions.begin() as session:
        persist_endpoint(session, lease, batch, snapshot, "orders")
        complete_sync(session, lease, batch, snapshot, settings)
    with sessions() as session:
        assert session.get(OrderItem, child_id).quantity == old_quantity
    report = client.get("/api/v1/reports/latest").json()
    assert report["metrics"]["paid_sales_fen"]["value"] == 31600


def test_missing_new_payment_preserves_confirmed_fact(system):
    sessions, settings, client = system
    headers = owner(client)
    drain(sessions, settings)
    snapshot = snapshot_for(settings)
    incoming = next(r for r in snapshot["orders"] if r["status_raw"] in {1,200,201})
    with sessions() as session:
        row = session.scalar(select(PlatformOrder).where(PlatformOrder.platform_order_id == incoming["platform_order_id"]))
        order_id, amount, paid_at = row.id, row.paid_amount_fen, row.paid_at
    newer = (datetime.fromisoformat(incoming["platform_updated_at"]) + timedelta(seconds=1)).isoformat()
    incoming.update(platform_updated_at=newer, updated_at_platform=newer, paid_amount_fen=None, paid_at=None, issues=["missing_pay_amount","missing_pay_time"])
    lease, batch = sync_lease(sessions, client, headers, snapshot)
    with sessions.begin() as session:
        persist_endpoint(session, lease, batch, snapshot, "orders")
    with sessions() as session:
        row = session.get(PlatformOrder, order_id)
        assert row.paid_amount_fen == amount
        assert row.paid_at == paid_at


def test_unmapped_package_cannot_generate_draft(system):
    sessions, settings, client = system
    headers = owner(client)
    drain(sessions, settings)
    product = client.get("/api/v1/products").json()[0]
    payload = {k:v for k,v in product["package_input"].items() if k not in {"id","input_version","source","confirmed_at"}}
    payload["single_sku_confirmed"] = False
    assert client.put(f'/api/v1/products/{product["id"]}/input', json=payload, headers=headers).status_code == 200
    response = client.post(f'/api/v1/products/{product["id"]}/propose', json={}, headers=headers)
    assert response.status_code == 409, response.text
