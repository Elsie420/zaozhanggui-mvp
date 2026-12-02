"""Incremental platform migration and independent connection scheduling contracts."""
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
import sqlalchemy as sa
from alembic import command
from sqlalchemy.exc import IntegrityError

from app import models
from app.runtime.scheduler import enqueue_due
from app.services.common import scope_values
from test_migrations import pg, seed_scope
from test_runtime import runtime, DUE, BUSINESS_DATE


def add_connection(session, runtime, platform="MEITUAN_CATERING"):
    connection = models.PlatformConnection(id=uuid4(), **scope_values(runtime.actor),
        platform=platform, alias="另一平台", status="READY", binding_version=1, mode_version=1)
    session.add(connection)
    session.flush()
    source = models.SourceScope(id=uuid4(), **scope_values(runtime.actor), connection_id=connection.id,
        platform=platform, provider_environment="LOCAL_MOCK", binding_version=1,
        order_account_id="mock-account", refund_account_id="mock-account", bound_poi_id="mock-poi",
        contract_version="v1", identity_hash=uuid4().hex * 2, dataset_version="v1", scenario="normal",
        fixture_business_date=BUSINESS_DATE)
    session.add(source)
    session.flush()
    connection.active_source_scope_id = source.id
    return connection, source


def test_existing_schedule_backfills_connection_without_rewriting_source_or_task(pg):
    conn, cfg = pg
    command.upgrade(cfg, "0002_mvp_schema")
    scope = seed_scope(conn)
    schedule, task, run = uuid4(), uuid4(), uuid4()
    conn.execute(sa.text("INSERT INTO report_schedules(id,tenant_id,store_id,schedule_type,timezone) "
        "VALUES (:id,:tenant,:store,'DAILY_REPORT','Asia/Shanghai')"), {**scope, "id": schedule})
    conn.execute(sa.text("INSERT INTO tasks(id,request_id,goal,status,tenant_id,store_id,source_scope_id,"
        "task_type,connection_id,binding_version,mode_version,trigger,rule_version,contract_version) "
        "VALUES (:id,:request,'既有任务','queued',:tenant,:store,:source,'sync_store',:connection,1,1,'schedule','v1','v1')"),
        {**scope, "id": task, "request": uuid4()})
    conn.execute(sa.text("INSERT INTO schedule_runs(id,tenant_id,store_id,source_scope_id,schedule_id,"
        "business_date,schedule_type,mode_version,binding_version,task_id,state,planned_at,actual_enqueued_at) "
        "VALUES (:id,:tenant,:store,:source,:schedule,'2026-11-16','DAILY_REPORT',1,1,:task,'QUEUED',now(),now())"),
        {**scope, "id": run, "schedule": schedule, "task": task})
    conn.commit()
    command.upgrade(cfg, "head")
    row = conn.execute(sa.text("SELECT * FROM schedule_runs WHERE id=:id"), {"id": run}).mappings().one()
    assert row["connection_id"] == scope["connection"]
    assert row["source_scope_id"] == scope["source"] and row["task_id"] == task
    assert conn.scalar(sa.text("SELECT goal FROM tasks WHERE id=:id"), {"id": task}) == "既有任务"


@pytest.mark.parametrize("platform", ["MEITUAN_CATERING", "TAOBAO_SHANGOU_INSTORE"])
def test_new_platforms_accept_mock_but_reject_douyin_live_environments(pg, platform):
    conn, cfg = pg
    command.upgrade(cfg, "head")
    scope = seed_scope(conn)
    connection = uuid4()
    conn.execute(models.PlatformConnection.__table__.insert().values(id=connection,
        tenant_id=scope["tenant"], store_id=scope["store"], platform=platform, alias=platform, status="REGISTERED"))
    values = dict(id=uuid4(), tenant_id=scope["tenant"], store_id=scope["store"], connection_id=connection,
        platform=platform, provider_environment="LOCAL_MOCK", binding_version=1, order_account_id="mock",
        refund_account_id="mock", bound_poi_id="poi", dataset_version="v1", scenario="normal",
        contract_version="v1", identity_hash="c" * 64)
    conn.execute(models.SourceScope.__table__.insert().values(**values))
    for environment in ("DOUYIN_PRODUCTION", "DOUYIN_OFFICIAL_TEST"):
        with pytest.raises(IntegrityError), conn.begin_nested():
            conn.execute(models.SourceScope.__table__.insert().values(**dict(values, id=uuid4(),
                provider_environment=environment, dataset_version=None, scenario=None)))


def test_source_cannot_claim_another_platform_than_its_connection(pg):
    conn, cfg = pg
    command.upgrade(cfg, "head")
    scope = seed_scope(conn)
    with pytest.raises(IntegrityError), conn.begin_nested():
        conn.execute(models.SourceScope.__table__.insert().values(id=uuid4(), tenant_id=scope["tenant"],
            store_id=scope["store"], connection_id=scope["connection"], platform="MEITUAN_CATERING",
            provider_environment="LOCAL_MOCK", binding_version=1, order_account_id="mock",
            refund_account_id="mock", bound_poi_id="poi", dataset_version="v1", scenario="normal",
            contract_version="v1", identity_hash="d" * 64))


def test_each_connection_gets_its_own_daily_run_and_concurrent_ticks_do_not_duplicate(runtime):
    with runtime.sessions.begin() as session:
        other, _ = add_connection(session, runtime)
        other_id = other.id

    def tick():
        with runtime.sessions.begin() as session:
            return len(enqueue_due(session, at=DUE))

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda _: tick(), range(2)))
    tick()
    with runtime.sessions() as session:
        runs = session.scalars(sa.select(models.ScheduleRun)).all()
        assert {r.connection_id for r in runs} == {runtime.connection_id, other_id}
        assert len(runs) == 2
        for run in runs:
            task = session.get(models.TaskRow, run.task_id)
            assert task.connection_id == run.connection_id
            assert task.source_scope_id == run.source_scope_id


def test_locked_connection_does_not_suppress_another_platform(runtime):
    with runtime.sessions.begin() as session:
        other, _ = add_connection(session, runtime)
        other_id = other.id
    with runtime.sessions.begin() as locked:
        locked.execute(sa.select(models.PlatformConnection).where(
            models.PlatformConnection.id == runtime.connection_id).with_for_update())
        with runtime.sessions.begin() as session:
            created = enqueue_due(session, at=DUE)
            assert [r.connection_id for r in created] == [other_id]


def test_schedule_connection_must_match_its_source(runtime):
    with runtime.sessions.begin() as session:
        other, _ = add_connection(session, runtime)
        other_id = other.id
        enqueue_due(session, at=DUE)
    with runtime.sessions.begin() as session:
        run = session.scalar(sa.select(models.ScheduleRun).where(
            models.ScheduleRun.connection_id == runtime.connection_id))
        with pytest.raises(IntegrityError), session.begin_nested():
            run.connection_id = other_id
            session.flush()
