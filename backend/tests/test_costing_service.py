"""Saved costing contracts use PostgreSQL, owner sessions and scoped snapshots."""
from concurrent.futures import ThreadPoolExecutor
import csv
from io import StringIO
from threading import Barrier
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError

from app.costing import service
from app.costing.models import CostWorksheet, CostWorksheetConfirmation, CostWorksheetVersion
from app.costing.schemas import WorksheetInput
from app.models import Membership, Store, Tenant, User
from app.services.common import Actor, now
from test_business_flow import admin, owner, system


PLATFORMS = ("DOUYIN_LIFE", "MEITUAN_CATERING", "TAOBAO_SHANGOU_INSTORE")


def sample(**changes):
    return {"name": "双人套餐", "note": "商家录入的采购价与渠道假设", "data_source": "merchant",
        "selected_platform": "DOUYIN_LIFE", "sale_price_fen": 1000, "merchant_discount_fen": 100,
        "platform_subsidy_fen": 20, "target_margin_bps": 2000, "monthly_volume": 100, "costs_reviewed": True,
        "ingredients": [{"id": "ingredient-1", "dish": "小炒", "name": "蔬菜", "purchase_price_fen": 1000,
                         "purchase_quantity": "1", "purchase_unit": "kg", "usage_quantity": "100",
                         "usage_unit": "g", "yield_bps": 8000}],
        "variable_costs": [{"id": "packaging-1", "name": "餐盒", "category": "packaging", "amount_fen": 50}],
        "overheads": [{"id": "rent-1", "name": "房租分摊", "monthly_cost_fen": 10000}],
        "channels": [{"platform": platform, "rates_reviewed": platform == "DOUYIN_LIFE",
                      "fees": ([{"id": "fee-douyin", "name": "平台技术费", "kind": "platform", "rate_bps": 500,
                                 "fixed_fen": 0, "basis": "sale_price"}] if platform == "DOUYIN_LIFE" else [])}
                     for platform in PLATFORMS], **changes}


@pytest.fixture
def costing(system):
    sessions, settings, client = system
    headers = owner(client)
    with sessions() as session:
        user = session.scalar(select(User).where(User.login_name == "owner"))
        member = session.scalar(select(Membership).where(Membership.user_id == user.id))
        actor = Actor(user.id, member.tenant_id, member.store_id, member.id, user.display_name)
    return sessions, settings, client, headers, actor


def save(client, headers, worksheet_id, data, expected=0):
    return client.put(f"/api/v1/costing/worksheets/{worksheet_id}", headers=headers,
                      json={"expected_version": expected, "data": data})


def confirm(client, headers, item, **changes):
    return client.post(f"/api/v1/costing/worksheets/{item['id']}/confirm", headers=headers,
                       json={"expected_version": item["version"], "content_hash": item["content_hash"], **changes})


def other_actor(sessions):
    with sessions.begin() as session:
        tenant = Tenant(name="隔离商家", status="ACTIVE")
        user = User(login_name="costing-" + uuid4().hex, display_name="另店店长", password_hash="unused",
                    system_role="NONE", status="ACTIVE", password_changed_at=now())
        session.add_all([tenant, user])
        session.flush()
        store = Store(tenant_id=tenant.id, name="隔离门店", timezone="Asia/Shanghai", status="ACTIVE")
        session.add(store)
        session.flush()
        member = Membership(user_id=user.id, tenant_id=tenant.id, store_id=store.id, role="OWNER", status="ACTIVE")
        session.add(member)
        session.flush()
        return Actor(user.id, tenant.id, store.id, member.id, user.display_name)


def test_preview_save_confirm_edit_and_exact_historical_export(costing, monkeypatch):
    sessions, _, client, headers, _ = costing
    worksheet_id = uuid4()
    data = sample()
    preview = client.post("/api/v1/costing/preview", headers=headers, json=data)
    assert preview.status_code == 200, preview.text
    calculation = preview.json()
    assert calculation["ingredient_total_fen"] == 125
    assert calculation["direct_cost_fen"] == 175
    assert calculation["allocated_overhead_fen"] == 100
    assert calculation["merchant_receivable_fen"] == 920
    assert calculation["channels"][0]["fee_total_fen"] == 50
    assert calculation["channels"][0]["estimated_profit_fen"] == 595
    first = save(client, headers, worksheet_id, data)
    assert first.status_code == 200, first.text
    first = first.json()
    assert first["version"] == 1 and first["status"] == "draft"
    assert first["calculation"] == calculation
    assert confirm(client, headers, first, content_hash="0" * 64).status_code == 409
    approved = confirm(client, headers, first)
    assert approved.status_code == 200, approved.text
    approved = approved.json()
    assert approved["status"] == "confirmed" and approved["confirmed_at"]
    assert confirm(client, headers, approved).json() == approved
    assert save(client, headers, worksheet_id, data, expected=0).json() == approved
    changed = save(client, headers, worksheet_id, {**data, "name": "调整后的套餐"}, expected=1)
    assert changed.status_code == 200, changed.text
    changed = changed.json()
    assert changed["version"] == 2 and changed["status"] == "draft" and changed["confirmed_at"] is None
    assert changed["content_hash"] != first["content_hash"]
    assert save(client, headers, worksheet_id, {**data, "note": "过期窗口"}, expected=1).status_code == 409
    assert confirm(client, headers, first).status_code == 409

    monkeypatch.setattr(service, "calculate", lambda *_args: pytest.fail("historical results must not be recalculated"))
    versions = client.get(f"/api/v1/costing/worksheets/{worksheet_id}/versions").json()
    assert [item["version"] for item in versions] == [2, 1]
    assert versions[1] == approved
    assert client.get("/api/v1/costing/worksheets").json() == [changed]
    exported = client.get(f"/api/v1/costing/worksheets/{worksheet_id}/export?version=1")
    assert exported.status_code == 200, exported.text
    assert exported.json()["filename"].endswith("-v1.csv")
    content = exported.json()["content"]
    assert content.startswith("\ufeff") and "双人套餐" in content and "调整后的套餐" not in content
    assert "商家已核对" in content and "未经平台结算核对" in content and "平台技术费" in content
    assert client.get(f"/api/v1/costing/worksheets/{worksheet_id}/export?version=999").status_code == 404
    assert client.get(f"/api/v1/costing/worksheets/{worksheet_id}/export").status_code == 422
    with sessions() as session:
        assert session.scalar(select(func.count()).select_from(CostWorksheetVersion)) == 2
        assert session.scalar(select(func.count()).select_from(CostWorksheetConfirmation)) == 1


def test_confirmation_requires_merchant_review_and_allows_reviewed_losses(costing):
    _, _, client, headers, _ = costing
    worksheet_id, version = uuid4(), 0
    unchecked_fees = sample()["channels"]
    unchecked_fees[0]["rates_reviewed"] = False
    cases = [(sample(data_source="example"), "COSTING_EXAMPLE_NOT_CONFIRMABLE"),
             (sample(costs_reviewed=False), "COSTING_COSTS_NOT_REVIEWED"),
             (sample(channels=unchecked_fees), "COSTING_RATES_NOT_REVIEWED"),
             (sample(monthly_volume=None), "COSTING_CONFIRM_BLOCKED"),
             (sample(ingredients=[]), "COSTING_CONFIRM_BLOCKED")]
    for data, code in cases:
        response = save(client, headers, worksheet_id, data, expected=version)
        assert response.status_code == 200, response.text
        item, version = response.json(), response.json()["version"]
        refused = confirm(client, headers, item)
        assert refused.status_code == 409 and refused.json()["detail"]["code"] == code, refused.text
    data = sample(sale_price_fen=100, merchant_discount_fen=0, platform_subsidy_fen=0)
    item = save(client, headers, worksheet_id, data, expected=version).json()
    assert item["calculation"]["channels"][0]["estimated_profit_fen"] < 0
    assert any(warning["code"] == "CONTRIBUTION_LOSS" and not warning["blocking"]
               for warning in item["calculation"]["warnings"])
    assert confirm(client, headers, item).json()["status"] == "confirmed"


def test_auth_csrf_strict_inputs_and_calculation_errors_are_not_server_errors(costing, monkeypatch):
    sessions, _, client, headers, _ = costing
    worksheet_id = uuid4()
    assert client.post("/api/v1/costing/preview", json=sample(), headers={"Origin": "http://testserver"}).status_code == 403
    assert save(client, {**headers, "Origin": "http://testserver.evil"}, worksheet_id, sample()).status_code == 403
    assert save(client, headers, worksheet_id, {**sample(), "calculation": {"estimated_profit_fen": 999999}}).status_code == 422
    assert save(client, headers, worksheet_id, sample(costs_reviewed="yes")).status_code == 422
    assert save(client, headers, worksheet_id, sample(sale_price_fen=True)).status_code == 422
    response = client.put(f"/api/v1/costing/worksheets/{worksheet_id}", headers=headers,
                          json={"expected_version": True, "data": sample()})
    assert response.status_code == 422

    def invalid(*_args):
        raise ValueError("simulated aggregate overflow")

    monkeypatch.setattr(service, "calculate", invalid)
    assert client.post("/api/v1/costing/preview", headers=headers, json=sample()).status_code == 422
    assert save(client, headers, worksheet_id, sample()).status_code == 422
    with sessions() as session:
        assert session.scalar(select(func.count()).select_from(CostWorksheet)) == 0
    admin(client)
    assert client.get("/api/v1/costing/worksheets").status_code == 403
    client.cookies.clear()
    assert client.get("/api/v1/costing/worksheets").status_code == 401


def test_scoped_reads_writes_and_database_references_cannot_cross_stores(costing):
    sessions, _, client, headers, actor = costing
    worksheet_id = uuid4()
    item = save(client, headers, worksheet_id, sample()).json()
    other = other_actor(sessions)
    with sessions() as session:
        assert service.list_worksheets(session, other) == []
        for operation in (lambda: service.worksheet_for(session, other, worksheet_id),
                          lambda: service.list_versions(session, other, worksheet_id),
                          lambda: service.export_worksheet(session, other, worksheet_id, 1)):
            with pytest.raises(HTTPException) as error:
                operation()
            assert error.value.status_code == 404
    with pytest.raises(HTTPException) as error:
        with sessions.begin() as session:
            service.confirm_worksheet(session, other, worksheet_id, 1, item["content_hash"])
    assert error.value.status_code == 404
    with pytest.raises(HTTPException) as error:
        with sessions.begin() as session:
            service.save_worksheet(session, other, worksheet_id, 0, WorksheetInput.model_validate(sample()))
    assert error.value.status_code == 409
    with pytest.raises(IntegrityError):
        with sessions.begin() as session:
            session.add(CostWorksheetVersion(tenant_id=other.tenant_id, store_id=other.store_id,
                worksheet_id=worksheet_id, version=2, schema_version="1", rule_version="test", content_hash="a" * 64,
                data=item["data"], calculation=item["calculation"], created_by=other.user_id))
    with sessions() as session:
        assert service.worksheet_json(session, actor, service.worksheet_for(session, actor, worksheet_id)) == item


def test_snapshots_confirmations_and_current_pointer_are_enforced_by_database(costing):
    sessions, _, client, headers, _ = costing
    worksheet_id = uuid4()
    item = save(client, headers, worksheet_id, sample()).json()
    assert confirm(client, headers, item).status_code == 200
    statements = [update(CostWorksheetVersion).values(data={}), delete(CostWorksheetVersion),
                  update(CostWorksheetConfirmation).values(content_hash="a" * 64), delete(CostWorksheetConfirmation),
                  update(CostWorksheet).values(current_content_hash="f" * 64)]
    for statement in statements:
        with pytest.raises(IntegrityError):
            with sessions.begin() as session:
                session.execute(statement)
    assert client.get(f"/api/v1/costing/worksheets/{worksheet_id}").json()["content_hash"] == item["content_hash"]


def test_concurrent_creation_with_same_uuid_is_idempotent(costing):
    sessions, _, _, _, actor = costing
    worksheet_id, barrier = uuid4(), Barrier(2)

    def create():
        barrier.wait(timeout=5)
        with sessions.begin() as session:
            return service.save_worksheet(session, actor, worksheet_id, 0, WorksheetInput.model_validate(sample()))

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(create) for _ in range(2)]
        first, second = [future.result(timeout=20) for future in futures]
    assert first == second and first["version"] == 1
    with sessions() as session:
        assert session.scalar(select(func.count()).select_from(CostWorksheetVersion)) == 1


def test_export_preserves_all_snapshot_items_and_escapes_formula_cells(costing):
    _, _, client, headers, _ = costing
    worksheet_id = uuid4()
    data = sample(name="=HYPERLINK(\"https://example.test\")", note="@SUM(1,2)")
    data["ingredients"][0]["name"] = "+SUM(1,2)"
    data["variable_costs"][0]["name"] = "-SUM(1,2)"
    item = save(client, headers, worksheet_id, data).json()
    response = client.get(f"/api/v1/costing/worksheets/{worksheet_id}/export?version={item['version']}")
    assert response.status_code == 200, response.text
    rows = list(csv.reader(StringIO(response.json()["content"].removeprefix("\ufeff"))))
    assert all(len(row) == 4 for row in rows)
    values = [row[3] for row in rows]
    assert "'=HYPERLINK(\"https://example.test\")" in values
    assert "'@SUM(1,2)" in values and "'+SUM(1,2)" in values and "'-SUM(1,2)" in values
    assert "采购数量" in [row[2] for row in rows] and "出成率（万分比）" in [row[2] for row in rows]
    assert "渠道费用明细" in [row[0] for row in rows] and "渠道费用计算" in [row[0] for row in rows]
    assert "草稿未确认" in values
