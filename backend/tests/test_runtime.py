"""Lease and durable scheduling contracts against an isolated PostgreSQL schema."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import date, datetime, time, timedelta, timezone
import importlib
import os
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import sessionmaker

from app.models import (DailyReport, Membership, Notification, PlatformConnection,
                        ReportSchedule, ScheduleRun, SourceScope, Store, SyncBatch,
                        SyncPartition, TaskRow, TaskRun, Tenant, User)
from app.runtime.queue import (LostLease, claim, enqueue, fenced, finish,
                               register_worker, renew)
from app.services.common import Actor, now, scope_values

UTC = timezone.utc
BUSINESS_DATE = date(2026, 11, 16)
DUE = datetime(2026, 11, 17, 0, 30, tzinfo=UTC)


@pytest.fixture
def runtime():
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL required for runtime contracts")
    base = create_engine(url)
    schema = "runtime_test_" + uuid4().hex
    with base.begin() as conn:
        conn.execute(text(f'CREATE SCHEMA "{schema}"'))
    engine = create_engine(url, connect_args={"options": f"-csearch_path={schema}"})
    sessions = sessionmaker(engine, expire_on_commit=False, autoflush=False)
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    config.set_main_option("script_location", str(Path(__file__).parents[1] / "alembic"))
    try:
        with engine.connect() as conn:
            config.attributes["connection"] = conn
            command.upgrade(config, "head")
        with sessions.begin() as session:
            tenant = Tenant(id=uuid4(), name="租约测试")
            user = User(id=uuid4(), login_name=str(uuid4()), display_name="老板",
                        password_hash="test-only", status="ACTIVE", password_changed_at=now())
            session.add_all([tenant, user]); session.flush()
            store = Store(id=uuid4(), tenant_id=tenant.id, name="测试店", timezone="Asia/Shanghai", status="ACTIVE")
            session.add(store); session.flush()
            member = Membership(id=uuid4(), tenant_id=tenant.id, store_id=store.id,
                                user_id=user.id, role="OWNER", status="ACTIVE")
            connection = PlatformConnection(id=uuid4(), tenant_id=tenant.id, store_id=store.id,
                                            platform="DOUYIN_LIFE", alias="测试", status="READY",
                                            binding_version=1, mode_version=1)
            session.add_all([member, connection]); session.flush()
            actor = Actor(user.id, tenant.id, store.id, member.id, "老板")
            source = make_source(session, actor, connection)
            connection.active_source_scope_id = source.id
            schedule = ReportSchedule(id=uuid4(), **scope_values(actor), schedule_type="DAILY_REPORT",
                                      timezone="Asia/Shanghai", local_time=time(8, 30), enabled=True)
            session.add(schedule)
            worker = register_worker(session)
        yield SimpleNamespace(sessions=sessions, actor=actor, connection_id=connection.id,
                              source_id=source.id, schedule_id=schedule.id, worker_id=worker)
    finally:
        engine.dispose()
        with base.begin() as conn:
            conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        base.dispose()


def make_source(session, actor, connection, *, live=False):
    source = SourceScope(id=uuid4(), **scope_values(actor), connection_id=connection.id,
                         platform="DOUYIN_LIFE", provider_environment="DOUYIN_PRODUCTION" if live else "LOCAL_MOCK",
                         binding_version=connection.binding_version, order_account_id="test-account",
                         refund_account_id="test-account", bound_poi_id="test-poi", contract_version="v1",
                         identity_hash=uuid4().hex * 2, dataset_version=None if live else "v1",
                         scenario=None if live else "normal", fixture_business_date=None if live else BUSINESS_DATE)
    session.add(source); session.flush()
    return source


def new_task(runtime, *, source_id=None, task_type="sync_store", payload=None):
    with runtime.sessions.begin() as session:
        task = enqueue(session, runtime.actor, session.get(PlatformConnection, runtime.connection_id),
                       session.get(SourceScope, source_id or runtime.source_id), task_type, payload or {})
        return task.id


def lease_task(runtime, task_id):
    with runtime.sessions.begin() as session:
        return claim(session, runtime.worker_id, task_id)


def expire(runtime, task_id, *, deadline=False, cancel=False, exhausted=False):
    with runtime.sessions.begin() as session:
        task = session.get(TaskRow, task_id)
        if deadline:
            task.deadline_at = now() - timedelta(seconds=1)
        if cancel:
            task.cancel_requested_at = now()
        if exhausted:
            task.takeover_count = 2
        if not cancel:
            task.lease_expires_at = now() - timedelta(seconds=1)


@pytest.mark.parametrize("reason,status,run_status", [
    ("cancel", "cancelled", "CANCELLED"),
    ("deadline", "timed_out", "TIMED_OUT"),
    ("exhausted", "timed_out", "TIMED_OUT"),
])
def test_reaper_closes_current_run_when_task_stops(runtime, reason, status, run_status):
    task_id = new_task(runtime)
    lease = lease_task(runtime, task_id)
    expire(runtime, task_id, **{reason: True})
    with runtime.sessions.begin() as session:
        assert claim(session, runtime.worker_id, task_id) is None
    with runtime.sessions() as session:
        task, run = session.get(TaskRow, task_id), session.get(TaskRun, lease.run_id)
        assert task.status == status
        assert run.status == run_status
        assert run.finished_at is not None
        assert run.error_code == task.error_code


@pytest.mark.parametrize("operation", [fenced, renew, finish])
def test_fencing_rejects_wrong_run_id(runtime, operation):
    lease = lease_task(runtime, new_task(runtime))
    forged = replace(lease, run_id=uuid4())
    with runtime.sessions.begin() as session, pytest.raises(LostLease):
        operation(session, forged, "succeeded") if operation is finish else operation(session, forged)


def test_fencing_refreshes_cancellation_from_database(runtime):
    lease = lease_task(runtime, new_task(runtime))
    with runtime.sessions() as stale:
        cached = stale.get(TaskRow, lease.task_id)
        assert cached.cancel_requested_at is None
        expire(runtime, lease.task_id, cancel=True)
        with pytest.raises(LostLease):
            fenced(stale, lease)


def test_takeover_preserves_deadline_checkpoint_budget_and_rejects_old_writer(runtime):
    task_id = new_task(runtime)
    original = lease_task(runtime, task_id)
    with runtime.sessions.begin() as session:
        task = session.get(TaskRow, task_id)
        deadline = task.deadline_at
        task.checkpoint, task.tool_calls_used = {"pages": 3}, 7
        task.lease_expires_at = now() - timedelta(seconds=1)
        replacement_worker = register_worker(session)
    with runtime.sessions.begin() as session:
        replacement = claim(session, replacement_worker, task_id)
        assert replacement.version == original.version + 1
    with runtime.sessions.begin() as session:
        task = fenced(session, replacement)
        assert task.deadline_at == deadline
        assert task.checkpoint == {"pages": 3} and task.tool_calls_used == 7
        assert (task.attempt_count, task.takeover_count) == (2, 1)
        assert session.get(TaskRun, original.run_id).status == "LOST_LEASE"
        renew(session, replacement)
        assert task.deadline_at == deadline
    for operation in (renew, finish):
        with runtime.sessions.begin() as session, pytest.raises(LostLease):
            operation(session, original, "succeeded") if operation is finish else operation(session, original)


def test_sync_lease_is_exclusive_per_source(runtime):
    first = lease_task(runtime, new_task(runtime))
    second_id = new_task(runtime)
    assert lease_task(runtime, second_id) is None
    with runtime.sessions.begin() as session:
        source = make_source(session, runtime.actor, session.get(PlatformConnection, runtime.connection_id))
    assert lease_task(runtime, new_task(runtime, source_id=source.id)) is not None
    with runtime.sessions.begin() as session:
        finish(session, first, "succeeded")
    assert lease_task(runtime, second_id) is not None


def test_takeover_moves_partition_lease_to_current_run(runtime):
    lease = lease_task(runtime, new_task(runtime))
    with runtime.sessions.begin() as session:
        task = session.get(TaskRow, lease.task_id)
        batch = SyncBatch(id=uuid4(), **scope_values(runtime.actor, runtime.source_id), task_id=task.id,
                          binding_version=1, requested_from=now()-timedelta(days=1), requested_to=now(),
                          status="RUNNING", contract_version="v1", coverage={}, started_at=now())
        session.add(batch); session.flush()
        partition = SyncPartition(id=uuid4(), **scope_values(runtime.actor, runtime.source_id), batch_id=batch.id,
                                  endpoint="ORDERS", query_basis="UPDATED_AT", window_start=batch.requested_from,
                                  window_end=batch.requested_to, status="RUNNING", checkpoint={"cursor": "page-3"},
                                  task_run_id=lease.run_id, lease_version=lease.version, lease_expires_at=task.lease_expires_at)
        session.add(partition)
        task.lease_expires_at = now()-timedelta(seconds=1)
    next_lease = lease_task(runtime, lease.task_id)
    with runtime.sessions() as session:
        current = session.get(SyncPartition, partition.id)
        assert (current.task_run_id, current.lease_version) == (next_lease.run_id, next_lease.version)
        assert current.checkpoint == {"cursor": "page-3"}


def test_finish_rejects_nonterminal_status(runtime):
    lease = lease_task(runtime, new_task(runtime))
    with runtime.sessions.begin() as session, pytest.raises(ValueError):
        finish(session, lease, "running")


def scheduler():
    return importlib.import_module("app.runtime.scheduler")


def use_live(runtime):
    with runtime.sessions.begin() as session:
        connection = session.get(PlatformConnection, runtime.connection_id)
        source = make_source(session, runtime.actor, connection, live=True)
        connection.active_source_scope_id = source.id
    return source.id


def test_schedule_uses_shanghai_0830_and_latest_due_period(runtime):
    use_live(runtime)
    with runtime.sessions.begin() as session:
        scheduler().enqueue_due(session, at=DUE-timedelta(minutes=1))
    with runtime.sessions() as session:
        runs = session.scalars(select(ScheduleRun)).all()
        assert [r.business_date for r in runs] == [BUSINESS_DATE-timedelta(days=1)]
        assert runs[0].planned_at == DUE-timedelta(days=1)
    with runtime.sessions.begin() as session:
        scheduler().enqueue_due(session, at=DUE+timedelta(days=10))
    with runtime.sessions() as session:
        runs = session.scalars(select(ScheduleRun).order_by(ScheduleRun.business_date)).all()
        assert [r.business_date for r in runs] == [BUSINESS_DATE-timedelta(days=1), BUSINESS_DATE+timedelta(days=10)]
        task = session.get(TaskRow, runs[-1].task_id)
        assert task.input_snapshot["business_date"] == str(BUSINESS_DATE+timedelta(days=10))
        assert task.requested_by is None and task.trigger == "schedule"


def test_mock_schedule_keeps_fixed_business_date_across_real_days(runtime):
    for at in (DUE, DUE+timedelta(days=10)):
        with runtime.sessions.begin() as session:
            scheduler().enqueue_due(session, at=at)
    with runtime.sessions() as session:
        runs = session.scalars(select(ScheduleRun)).all()
        assert len(runs) == 1
        assert runs[0].business_date == BUSINESS_DATE
        task = session.get(TaskRow, runs[0].task_id)
        assert task.input_snapshot["business_date"] == str(BUSINESS_DATE)
        assert runs[0].planned_at == DUE


def test_concurrent_schedulers_and_mode_switch_do_not_duplicate_period(runtime):
    use_live(runtime)
    def tick():
        with runtime.sessions.begin() as session:
            scheduler().enqueue_due(session, at=DUE)
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda _: tick(), range(2)))
    use_live(runtime)
    tick()
    with runtime.sessions() as session:
        assert session.scalar(select(func.count()).select_from(ScheduleRun)) == 1
        assert session.scalar(select(func.count()).select_from(TaskRow)) == 1


def add_report(session, runtime, task):
    report = DailyReport(id=uuid4(), **scope_values(runtime.actor, task.source_scope_id),
                         business_date=BUSINESS_DATE, revision=1, task_id=task.id,
                         metric_schema_version="v1", rule_version="v1", metrics={}, evidence={},
                         overall_quality="COMPLETE", data_as_of=now(), summary_mode="TEMPLATE",
                         summary="测试日报", facts=[], suggestions=[])
    session.add(report); session.flush()
    return report


@pytest.mark.parametrize("success", [True, False])
def test_scheduled_terminal_state_and_notification_are_atomic_and_idempotent(runtime, success):
    with runtime.sessions.begin() as session:
        scheduler().enqueue_due(session, at=DUE)
    with runtime.sessions() as session:
        run = session.scalar(select(ScheduleRun))
        task_id, run_id = run.task_id, run.id
    lease = lease_task(runtime, task_id)
    with runtime.sessions.begin() as session:
        assert session.get(ScheduleRun, run_id).state == "RUNNING"
        report = add_report(session, runtime, session.get(TaskRow, task_id)) if success else None
        task = finish(session, lease, "partial" if success else "failed",
                      {"report_id": str(report.id)} if report else None,
                      None if success else ("ALL_DATA_UNAVAILABLE", "未获取可用数据"))
        scheduler().record_delivery(session, task)
    with runtime.sessions() as session:
        run = session.get(ScheduleRun, run_id)
        assert run.state == ("DELIVERED" if success else "FAILED")
        notices = session.scalars(select(Notification)).all()
        assert len(notices) == 1
        assert notices[0].schedule_run_id == run_id
        assert notices[0].notification_type == ("DAILY_REPORT_READY" if success else "DAILY_REPORT_FAILED")
        assert (notices[0].report_id is not None) is success
        assert session.get(TaskRun, lease.run_id).status == ("PARTIAL" if success else "FAILED")


def test_manual_sync_has_no_automatic_notification(runtime):
    lease = lease_task(runtime, new_task(runtime))
    with runtime.sessions.begin() as session:
        report = add_report(session, runtime, session.get(TaskRow, lease.task_id))
        finish(session, lease, "succeeded", {"report_id": str(report.id)})
    with runtime.sessions() as session:
        assert session.scalar(select(func.count()).select_from(Notification)) == 0


def test_failed_schedule_retry_keeps_original_source_and_run(runtime):
    original_source = use_live(runtime)
    with runtime.sessions.begin() as session:
        scheduler().enqueue_due(session, at=DUE)
    with runtime.sessions() as session:
        run = session.scalar(select(ScheduleRun))
        run_id, original_task_id = run.id, run.task_id
    lease = lease_task(runtime, original_task_id)
    with runtime.sessions.begin() as session:
        finish(session, lease, "failed", error=("FETCH_FAILED", "获取失败"))
    use_live(runtime)
    with runtime.sessions.begin() as session:
        retried = scheduler().retry_schedule_run(session, run_id)
        assert retried.id == run_id
        assert retried.task_id != original_task_id
    with runtime.sessions() as session:
        run = session.get(ScheduleRun, run_id)
        task = session.get(TaskRow, run.task_id)
        assert run.source_scope_id == task.source_scope_id == original_source
        assert task.trigger == "backfill" and task.requested_by is None
        assert task.binding_version == run.binding_version and task.mode_version == run.mode_version
        assert session.scalar(select(func.count()).select_from(ScheduleRun)) == 1


def test_finish_preserves_pending_checkpoint_and_budget_changes(runtime):
    lease = lease_task(runtime, new_task(runtime))
    with runtime.sessions.begin() as session:
        task = fenced(session, lease)
        task.checkpoint, task.tool_calls_used = {"pages": 5}, 12
        finish(session, lease, "succeeded")
    with runtime.sessions() as session:
        task = session.get(TaskRow, lease.task_id)
        assert task.checkpoint == {"pages": 5} and task.tool_calls_used == 12


def test_parallel_claims_only_grant_one_sync_lease_for_source(runtime):
    task_ids = [new_task(runtime), new_task(runtime)]
    with runtime.sessions.begin() as session:
        second_worker = register_worker(session)
    def take(pair):
        worker_id, task_id = pair
        with runtime.sessions.begin() as session:
            return claim(session, worker_id, task_id)
    with ThreadPoolExecutor(max_workers=2) as pool:
        leases = list(pool.map(take, zip((runtime.worker_id, second_worker), task_ids)))
    assert sum(lease is not None for lease in leases) == 1


def test_cancelled_scheduled_task_does_not_wait_for_not_before(runtime):
    with runtime.sessions.begin() as session:
        run = scheduler().enqueue_due(session, at=DUE)[0]
        task = session.get(TaskRow, run.task_id)
        task.not_before, task.cancel_requested_at = now()+timedelta(hours=1), now()
    assert lease_task(runtime, run.task_id) is None
    with runtime.sessions() as session:
        assert session.get(TaskRow, run.task_id).status == "cancelled"
        assert session.get(ScheduleRun, run.id).state == "FAILED"
        assert session.scalar(select(Notification)).notification_type == "DAILY_REPORT_FAILED"
        assert session.scalar(select(func.count()).select_from(TaskRun)) == 0


def test_rolled_back_delivery_keeps_task_run_and_notifications_unfinished(runtime):
    with runtime.sessions.begin() as session:
        run = scheduler().enqueue_due(session, at=DUE)[0]
    lease = lease_task(runtime, run.task_id)
    with pytest.raises(RuntimeError), runtime.sessions.begin() as session:
        report = add_report(session, runtime, session.get(TaskRow, lease.task_id))
        finish(session, lease, "succeeded", {"report_id": str(report.id)})
        raise RuntimeError("simulate commit failure")
    with runtime.sessions() as session:
        assert session.get(TaskRow, lease.task_id).status == "running"
        assert session.get(TaskRun, lease.run_id).status == "RUNNING"
        assert session.get(ScheduleRun, run.id).state == "RUNNING"
        assert session.scalar(select(func.count()).select_from(DailyReport)) == 0
        assert session.scalar(select(func.count()).select_from(Notification)) == 0


def test_retry_reuses_daily_notice_after_failure_and_ready_delivery(runtime):
    with runtime.sessions.begin() as session:
        run = scheduler().enqueue_due(session, at=DUE)[0]
    lease = lease_task(runtime, run.task_id)
    with runtime.sessions.begin() as session:
        finish(session, lease, "failed", error=("FETCH_FAILED", "获取失败"))
        notice_id = session.scalar(select(Notification.id))
    with runtime.sessions.begin() as session:
        retried = scheduler().retry_schedule_run(session, run.id)
        retried_task_id = retried.task_id
        assert scheduler().retry_schedule_run(session, run.id).task_id == retried_task_id
    lease = lease_task(runtime, retried_task_id)
    with runtime.sessions.begin() as session:
        report = add_report(session, runtime, session.get(TaskRow, lease.task_id))
        finish(session, lease, "succeeded", {"report_id": str(report.id)})
    with runtime.sessions() as session:
        notices = session.scalars(select(Notification)).all()
        assert len(notices) == 1 and notices[0].id == notice_id
        assert notices[0].notification_type == "DAILY_REPORT_READY"
        assert notices[0].report_id == report.id and notices[0].task_id == retried_task_id
        assert session.get(ScheduleRun, run.id).state == "DELIVERED"


def test_mock_schedule_waits_for_fixed_period_and_honors_disabled_plan(runtime):
    with runtime.sessions.begin() as session:
        assert scheduler().enqueue_due(session, at=DUE-timedelta(minutes=1)) == []
        session.get(ReportSchedule, runtime.schedule_id).enabled = False
    with runtime.sessions.begin() as session:
        assert scheduler().enqueue_due(session, at=DUE) == []
    with runtime.sessions() as session:
        assert session.scalar(select(func.count()).select_from(ScheduleRun)) == 0


@pytest.mark.parametrize("operation", [renew, finish])
def test_expired_lease_cannot_write_even_before_takeover(runtime, operation):
    lease = lease_task(runtime, new_task(runtime))
    expire(runtime, lease.task_id)
    with runtime.sessions.begin() as session, pytest.raises(LostLease):
        operation(session, lease, "succeeded") if operation is finish else operation(session, lease)


def test_scheduled_mock_executes_real_connector_to_report_and_notification(runtime):
    from app.config import Settings
    from app.douyin import fixture_context
    from app.runtime.executor import process_one

    context = fixture_context()
    business_date = date.fromisoformat(context["business_date"])
    with runtime.sessions.begin() as session:
        connection = session.get(PlatformConnection, runtime.connection_id)
        source = SourceScope(id=uuid4(), **scope_values(runtime.actor), connection_id=connection.id,
            platform="DOUYIN_LIFE", provider_environment="LOCAL_MOCK", binding_version=connection.binding_version,
            order_account_id=context["account_id"], refund_account_id=context["account_id"],
            bound_poi_id=context["poi_id"], dataset_version=context["dataset_version"], scenario="normal",
            fixture_business_date=business_date, contract_version="v1", identity_hash=uuid4().hex*2)
        session.add(source); session.flush()
        connection.active_source_scope_id = source.id
    with runtime.sessions.begin() as session:
        at = datetime.combine(business_date+timedelta(days=1), time(0, 30), UTC)
        run = scheduler().enqueue_due(session, at=at)[0]
    settings = Settings(_env_file=None, app_env="test", llm_provider="stub")
    assert process_one(runtime.sessions, settings, runtime.worker_id, run.task_id, raise_errors=True)
    with runtime.sessions() as session:
        task = session.get(TaskRow, run.task_id)
        assert task.status == "succeeded" and task.requested_by is None
        report = session.scalar(select(DailyReport).where(DailyReport.task_id == task.id))
        assert report.business_date == business_date
        assert report.metrics["paid_sales_fen"]["value"] == 31600
        assert session.get(ScheduleRun, run.id).state == "DELIVERED"
        notice = session.scalar(select(Notification))
        assert notice.report_id == report.id and notice.notification_type == "DAILY_REPORT_READY"
