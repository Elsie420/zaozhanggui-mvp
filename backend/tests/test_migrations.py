"""Real PostgreSQL migration and integrity contracts.

Set TEST_DATABASE_URL to an expendable PostgreSQL database. Each test creates
and removes its own random schema; no existing application table is touched.
"""
import os
from pathlib import Path
from uuid import uuid4

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from sqlalchemy.exc import IntegrityError, DBAPIError

from app.db import Base
from app import models


TABLES = {
    "tenants", "users", "stores", "memberships", "auth_sessions",
    "platform_connections", "source_scopes", "connection_checks",
    "connection_verifications", "sync_batches", "sync_partitions",
    "platform_products", "platform_orders", "order_items",
    "platform_certificates", "verification_records", "after_sale_orders",
    "refund_items", "package_inputs", "cost_versions", "daily_reports",
    "package_drafts", "draft_versions", "draft_confirmations", "draft_exports",
    "tasks", "task_runs", "task_events", "tool_invocations", "model_usage",
    "audit_logs", "idempotency_keys", "report_schedules", "schedule_runs",
    "notifications", "worker_heartbeats",
    "media_works", "media_steps", "media_assets",
    "chat_conversations", "chat_messages", "chat_send_keys", "chat_actions",
    "model_config_versions",
    "media_model_config",
    "merchant_model_profiles", "media_preferences",
    "customer_conversations", "customer_messages", "customer_settings", "customer_reply_jobs",
    "cost_worksheets", "cost_worksheet_versions", "cost_worksheet_confirmations",
}


def test_models_expose_complete_physical_schema():
    assert set(Base.metadata.tables) == TABLES
    assert models.TaskRow.__table__.c.task_type.server_default is not None


@pytest.fixture
def pg():
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL is required for PostgreSQL migration tests")
    engine = sa.create_engine(url)
    schema = "migration_test_" + uuid4().hex
    with engine.begin() as conn:
        conn.execute(sa.text(f'CREATE SCHEMA "{schema}"'))
    conn = engine.connect()
    conn.execute(sa.text(f'SET search_path TO "{schema}"'))
    conn.commit()
    cfg = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    cfg.set_main_option("script_location", str(Path(__file__).parents[1] / "alembic"))
    cfg.attributes["connection"] = conn
    try:
        yield conn, cfg
    finally:
        conn.rollback()
        conn.close()
        with engine.begin() as cleanup:
            cleanup.execute(sa.text(f'DROP SCHEMA "{schema}" CASCADE'))
        engine.dispose()


def test_empty_database_upgrades_to_single_complete_head(pg):
    conn, cfg = pg
    command.upgrade(cfg, "head")
    assert set(sa.inspect(conn).get_table_names()) == TABLES | {"alembic_version"}
    assert conn.scalar(sa.text("SELECT count(*) FROM alembic_version")) == 1


def test_existing_task_identity_content_and_status_survive_upgrade(pg):
    conn, cfg = pg
    command.upgrade(cfg, "0001_create_tasks")
    task_id, request_id = uuid4(), uuid4()
    conn.execute(sa.text("INSERT INTO tasks(id,request_id,goal,status,result,created_at,updated_at) "
                         "VALUES (:id,:request,'历史任务','succeeded','原始结果',now(),now())"),
                 {"id": task_id, "request": request_id})
    conn.commit()
    command.upgrade(cfg, "head")
    row = conn.execute(sa.text("SELECT * FROM tasks WHERE id=:id"), {"id": task_id}).mappings().one()
    assert (row["request_id"], row["goal"], row["status"], row["result"]) == (request_id, "历史任务", "succeeded", "原始结果")
    assert (row["task_type"], row["trigger"], row["tenant_id"], row["store_id"], row["source_scope_id"]) == ("legacy_echo", "legacy", None, None, None)


def seed_scope(conn):
    """Insert only valid identity/source prerequisites, using the frozen schema."""
    tenant, store, user, member, connection, source = (uuid4() for _ in range(6))
    conn.execute(sa.text("INSERT INTO tenants(id,name) VALUES (:id,'测试租户')"), {"id": tenant})
    conn.execute(sa.text("INSERT INTO stores(id,tenant_id,name,timezone,status) VALUES (:id,:tenant,'测试店','Asia/Shanghai','ACTIVE')"), {"id": store, "tenant": tenant})
    conn.execute(sa.text("INSERT INTO users(id,login_name,display_name,password_hash,status,password_changed_at) VALUES (:id,:login,'老板','test-hash','ACTIVE',now())"), {"id": user, "login": str(user)})
    conn.execute(sa.text("INSERT INTO memberships(id,tenant_id,store_id,user_id,role,status) VALUES (:id,:tenant,:store,:user,'OWNER','ACTIVE')"), {"id": member, "tenant": tenant, "store": store, "user": user})
    conn.execute(sa.text("INSERT INTO platform_connections(id,tenant_id,store_id,platform,alias,status) VALUES (:id,:tenant,:store,'DOUYIN_LIFE','测试连接','REGISTERED')"), {"id": connection, "tenant": tenant, "store": store})
    source_values = dict(id=source, tenant=tenant, store=store, connection=connection, identity="a" * 64)
    conn.execute(sa.text("INSERT INTO source_scopes(id,tenant_id,store_id,connection_id,platform,provider_environment,binding_version,order_account_id,refund_account_id,bound_poi_id,dataset_version,scenario,contract_version,identity_hash) VALUES (:id,:tenant,:store,:connection,'DOUYIN_LIFE','LOCAL_MOCK',1,'mock-order','mock-refund','mock-poi','v1','normal','v1',:identity)"), source_values)
    return dict(tenant=tenant, store=store, user=user, member=member, connection=connection, source=source)


def test_owner_session_cannot_borrow_another_users_membership(pg):
    conn, cfg = pg
    command.upgrade(cfg, "head")
    scope = seed_scope(conn)
    other = uuid4()
    conn.execute(sa.text("INSERT INTO users(id,login_name,display_name,password_hash,status,password_changed_at) VALUES (:id,:login,'其他人','test-hash','ACTIVE',now())"), {"id": other, "login": str(other)})
    with pytest.raises(IntegrityError), conn.begin_nested():
        conn.execute(sa.text("INSERT INTO auth_sessions(id,user_id,privilege_mode,tenant_id,store_id,membership_id,token_hash,csrf_hash,expires_at) VALUES (:id,:other,'OWNER',:tenant,:store,:member,:hash,:hash,now()+interval '12 hours')"), {**scope, "id": uuid4(), "other": other, "hash": "b" * 64})


def test_cross_store_source_and_source_identity_mutation_are_rejected(pg):
    conn, cfg = pg
    command.upgrade(cfg, "head")
    scope = seed_scope(conn)
    other = seed_scope(conn)
    with pytest.raises(IntegrityError), conn.begin_nested():
        conn.execute(sa.text("UPDATE platform_connections SET active_source_scope_id=:source WHERE id=:connection"), {"source": other["source"], "connection": scope["connection"]})
    with pytest.raises(DBAPIError), conn.begin_nested():
        conn.execute(sa.text("UPDATE source_scopes SET order_account_id='changed' WHERE id=:source"), scope)


def test_business_task_requires_scope_and_connection(pg):
    conn, cfg = pg
    command.upgrade(cfg, "head")
    with pytest.raises(IntegrityError), conn.begin_nested():
        conn.execute(sa.text("INSERT INTO tasks(id,request_id,goal,status,task_type,trigger) VALUES (:id,:request,'同步','queued','sync_store','schedule')"), {"id": uuid4(), "request": uuid4()})


def test_cross_source_fact_reference_is_rejected(pg):
    conn, cfg = pg
    command.upgrade(cfg, "head")
    scope = seed_scope(conn)
    other = {**scope, "source": uuid4()}
    conn.execute(sa.text("INSERT INTO source_scopes(id,tenant_id,store_id,connection_id,platform,provider_environment,binding_version,order_account_id,refund_account_id,bound_poi_id,dataset_version,scenario,contract_version,identity_hash) VALUES (:source,:tenant,:store,:connection,'DOUYIN_LIFE','LOCAL_MOCK',1,'mock-order','mock-refund','mock-poi','v2','normal','v1',:identity)"), {**other, "identity": "d" * 64})
    task, batch, order = uuid4(), uuid4(), uuid4()
    conn.execute(sa.text("INSERT INTO tasks(id,request_id,goal,status,tenant_id,store_id,source_scope_id,task_type,connection_id,binding_version,mode_version,trigger,rule_version,contract_version) VALUES (:id,:request,'同步','queued',:tenant,:store,:source,'sync_store',:connection,1,1,'schedule','v1','v1')"), {**scope, "id": task, "request": uuid4()})
    conn.execute(sa.text("INSERT INTO sync_batches(id,tenant_id,store_id,source_scope_id,task_id,binding_version,requested_from,requested_to,status,contract_version,coverage,started_at) VALUES (:id,:tenant,:store,:source,:task,1,now(),now()+interval '1 day','RUNNING','v1','{}',now())"), {**scope, "id": batch, "task": task})
    with pytest.raises(IntegrityError), conn.begin_nested():
        conn.execute(sa.text("INSERT INTO platform_orders(id,tenant_id,store_id,source_scope_id,last_seen_batch_id,observed_at,normalized_hash,platform_order_id,merchant_account_id,payment_fact_quality) VALUES (:id,:tenant,:store,:source,:batch,now(),:hash,'order-1','mock-order','COMPLETE')"), {**other, "id": order, "batch": batch, "hash": "c" * 64})


def insert_row(conn, model, **values):
    table = model.__table__
    return conn.scalar(table.insert().values(**values).returning(table.c.id))


def business_prerequisites(conn):
    from datetime import datetime, timezone
    from datetime import timedelta
    scope = seed_scope(conn)
    ts = datetime.now(timezone.utc)
    full = dict(tenant_id=scope["tenant"], store_id=scope["store"], source_scope_id=scope["source"])
    task = insert_row(conn, models.TaskRow, **full, request_id=uuid4(), goal="测试业务", status="queued", task_type="sync_store", connection_id=scope["connection"], binding_version=1, mode_version=1, trigger="schedule", rule_version="v1", contract_version="v1")
    batch = insert_row(conn, models.SyncBatch, **full, task_id=task, binding_version=1, requested_from=ts, requested_to=ts + timedelta(days=1), status="COMPLETE", contract_version="v1", coverage={}, started_at=ts)
    def product(platform_id):
        return insert_row(conn, models.PlatformProduct, **full, last_seen_batch_id=batch, observed_at=ts, normalized_hash="e" * 64, platform_product_id=platform_id, support_status="SUPPORTED", details={})
    a, b = product("a"), product("b")
    def package(product_id):
        return insert_row(conn, models.PackageInput, **full, product_id=product_id, input_version=1, package_kind="INTERNAL_UNMAPPED", sku_evidence={}, package_content=[], input_hash="f" * 64, confirmed_by=scope["user"], confirmed_at=ts, source_kind="OWNER_INPUT")
    ia, ib = package(a), package(b)
    return scope, full, task, a, b, ia, ib, ts


def test_cost_cannot_reference_another_product_input(pg):
    conn, cfg = pg
    command.upgrade(cfg, "head")
    scope, full, task, a, b, ia, ib, ts = business_prerequisites(conn)
    with pytest.raises(IntegrityError), conn.begin_nested():
        insert_row(conn, models.CostVersion, **full, product_id=a, package_input_id=ib, cost_version=1, ingredient_costs=[], packaging_cost_fen=0, total_cost_fen=2200, reference_price_fen=3800, target_margin_bps=4500, applicable_from=ts.date(), confirmed_by=scope["user"], confirmed_at=ts, input_hash="a" * 64, source_kind="OWNER_INPUT")


def test_current_draft_version_and_confirmation_integrity(pg):
    conn, cfg = pg
    command.upgrade(cfg, "head")
    scope, full, task, a, b, ia, ib, ts = business_prerequisites(conn)
    cost = insert_row(conn, models.CostVersion, **full, product_id=a, package_input_id=ia, cost_version=1, ingredient_costs=[], packaging_cost_fen=0, total_cost_fen=2200, reference_price_fen=3800, target_margin_bps=4500, applicable_from=ts.date(), confirmed_by=scope["user"], confirmed_at=ts, input_hash="a" * 64, source_kind="OWNER_INPUT")
    draft = insert_row(conn, models.PackageDraft, **full, product_id=a, origin_task_id=task, current_version=1, status="DRAFT")
    version = insert_row(conn, models.DraftVersion, **full, draft_id=draft, product_id=a, version=1, package_input_id=ia, cost_version_id=cost, input_hash="a" * 64, content_hash="b" * 64, rule_version="v1", title="未达底线", description="测试", content={}, proposed_price_fen=3900, minimum_price_fen=4000, validation_status="FAILED", validation_result={}, author_type="AGENT", summary_mode="TEMPLATE")
    conn.execute(sa.text("SET CONSTRAINTS ALL IMMEDIATE"))
    with pytest.raises(IntegrityError), conn.begin_nested():
        conn.execute(sa.text("UPDATE package_drafts SET current_version=2 WHERE id=:id"), {"id": draft})
    with pytest.raises(IntegrityError), conn.begin_nested():
        insert_row(conn, models.DraftConfirmation, **full, draft_id=draft, draft_version_id=version, confirmed_version=1, content_hash="b" * 64, confirmed_by=scope["user"], confirmed_at=ts)
    with pytest.raises(IntegrityError), conn.begin_nested():
        conn.execute(sa.text("UPDATE package_inputs SET input_hash=:hash WHERE id=:id"), {"hash": "c" * 64, "id": ia})


def test_head_can_downgrade_to_original_tasks_and_upgrade_again(pg):
    conn, cfg = pg
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "0001_create_tasks")
    assert set(sa.inspect(conn).get_table_names()) == {"tasks", "alembic_version"}
    assert {c["name"] for c in sa.inspect(conn).get_columns("tasks")} == {"id", "request_id", "goal", "status", "result", "created_at", "updated_at"}
    command.upgrade(cfg, "head")
    assert set(sa.inspect(conn).get_table_names()) == TABLES | {"alembic_version"}


def test_scoped_task_cannot_be_retargeted_after_creation(pg):
    conn, cfg = pg
    command.upgrade(cfg, "head")
    scope = seed_scope(conn)
    full = dict(tenant_id=scope["tenant"], store_id=scope["store"], source_scope_id=scope["source"])
    other = insert_row(conn, models.SourceScope, tenant_id=scope["tenant"], store_id=scope["store"], connection_id=scope["connection"], platform="DOUYIN_LIFE", provider_environment="LOCAL_MOCK", binding_version=1, order_account_id="mock-order", refund_account_id="mock-refund", bound_poi_id="mock-poi", dataset_version="v2", scenario="normal", contract_version="v1", identity_hash="d" * 64)
    task = insert_row(conn, models.TaskRow, **full, request_id=uuid4(), goal="锁定来源", status="queued", task_type="sync_store", connection_id=scope["connection"], binding_version=1, mode_version=1, trigger="schedule", rule_version="v1", contract_version="v1")
    with pytest.raises(IntegrityError), conn.begin_nested():
        conn.execute(sa.text("UPDATE tasks SET source_scope_id=:source WHERE id=:id"), {"id": task, "source": other})


def test_order_account_must_match_its_locked_source(pg):
    conn, cfg = pg
    command.upgrade(cfg, "head")
    scope, full, task, a, b, ia, ib, ts = business_prerequisites(conn)
    batch = conn.scalar(sa.select(models.SyncBatch.id).where(models.SyncBatch.task_id == task))
    with pytest.raises(IntegrityError), conn.begin_nested():
        insert_row(conn, models.PlatformOrder, **full, last_seen_batch_id=batch, observed_at=ts, normalized_hash="a" * 64, platform_order_id="mismatch", merchant_account_id="someone-else", payment_fact_quality="COMPLETE")
