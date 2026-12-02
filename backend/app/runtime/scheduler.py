"""Durable latest-period scheduling; callers commit each tick as one transaction."""
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from sqlalchemy import func, select

from ..models import (DailyReport, Membership, Notification, PlatformConnection,
                      ReportSchedule, ScheduleRun, SourceScope, Store, TaskRow,
                      Tenant, User)
from ..services.common import Actor, scope_values
from .queue import TERMINAL, enqueue

# The supported schedule is modern Asia/Shanghai (UTC+08:00), with no DST.
# A fixed offset also works in Windows installations without an IANA tzdata package.
SHANGHAI = timezone(timedelta(hours=8), "Asia/Shanghai")


def _owner(session, tenant_id, store_id):
    row = session.execute(select(Membership, User.display_name).join(User, User.id == Membership.user_id)
        .join(Store, Store.id == Membership.store_id).join(Tenant, Tenant.id == Membership.tenant_id)
        .where(Membership.tenant_id == tenant_id, Membership.store_id == store_id,
               Membership.role == "OWNER", Membership.status == "ACTIVE", User.status == "ACTIVE",
               Store.status == "ACTIVE", Tenant.status == "ACTIVE")
        .order_by(Membership.created_at, Membership.id).limit(1)).first()
    if row is None:
        return None
    member, display_name = row
    return Actor(member.user_id, tenant_id, store_id, member.id, display_name)


def _clock(session, at):
    value = at if at is not None else session.scalar(select(func.clock_timestamp()))
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("The scheduling clock must include a timezone")
    return value


def _latest_period(schedule, source, clock):
    local = clock.astimezone(SHANGHAI)
    if source.provider_environment == "LOCAL_MOCK":
        if source.fixture_business_date is None:
            return None
        business_date = source.fixture_business_date
        planned = datetime.combine(business_date + timedelta(days=1), schedule.local_time, SHANGHAI)
    else:
        planned = datetime.combine(local.date(), schedule.local_time, SHANGHAI)
        if planned > local:
            planned -= timedelta(days=1)
        business_date = planned.date() - timedelta(days=1)
    return (business_date, planned) if planned <= clock else None


def enqueue_due(session, *, at=None):
    """Enqueue the latest due period independently for each store connection.

    Call within ``session_factory.begin()`` from the worker tick. ``at`` is an
    optional aware clock for controlled scheduling tests. Concurrent schedulers
    and mode switches serialize on connection -> schedule; the DB uniqueness
    key includes connection but excludes source, so a source change cannot
    duplicate a connection's day or suppress another platform's delivery.
    """
    clock = _clock(session, at)
    candidates = session.scalars(select(ReportSchedule).where(ReportSchedule.enabled.is_(True),
        ReportSchedule.schedule_type == "DAILY_REPORT").order_by(ReportSchedule.id)).all()
    created = []
    for candidate in candidates:
        connection_ids = session.scalars(select(PlatformConnection.id).where(
            PlatformConnection.tenant_id == candidate.tenant_id, PlatformConnection.store_id == candidate.store_id,
            PlatformConnection.platform.in_(["DOUYIN_LIFE", "MEITUAN_CATERING", "TAOBAO_SHANGOU_INSTORE"]))
            .order_by(PlatformConnection.id)).all()
        for connection_id in connection_ids:
            connection = session.scalar(select(PlatformConnection).where(PlatformConnection.id == connection_id)
                .with_for_update(skip_locked=True).execution_options(populate_existing=True))
            if connection is None:
                continue
            schedule = session.scalar(select(ReportSchedule).where(ReportSchedule.id == candidate.id)
                .with_for_update(skip_locked=True).execution_options(populate_existing=True))
            if schedule is None or not schedule.enabled:
                continue
            schedule.last_evaluated_at = clock
            if schedule.timezone != "Asia/Shanghai" or not connection.active_source_scope_id:
                continue
            source = session.get(SourceScope, connection.active_source_scope_id)
            actor = _owner(session, schedule.tenant_id, schedule.store_id)
            if source is None or actor is None:
                continue
            period = _latest_period(schedule, source, clock)
            if period is None:
                continue
            business_date, planned = period
            existing = session.scalar(select(ScheduleRun.id).where(
                ScheduleRun.tenant_id == schedule.tenant_id, ScheduleRun.store_id == schedule.store_id,
                ScheduleRun.connection_id == connection.id, ScheduleRun.business_date == business_date,
                ScheduleRun.schedule_type == schedule.schedule_type))
            if existing is not None:
                continue
            task = enqueue(session, actor, connection, source, "sync_store", {"business_date": str(business_date)},
                           "schedule", binding_version=source.binding_version)
            run = ScheduleRun(id=uuid4(), **scope_values(actor, source.id), schedule_id=schedule.id,
                              connection_id=connection.id, business_date=business_date,
                              schedule_type=schedule.schedule_type, mode_version=task.mode_version,
                              binding_version=task.binding_version, task_id=task.id,
                              state="QUEUED", planned_at=planned, actual_enqueued_at=clock)
            session.add(run)
            session.flush()
            created.append(run)
    return created


def record_delivery(session, task):
    """Sync a scheduled task's state and deduplicated Owner notification.

    Queue claim/finish/reaping call this in their own transaction. Report creation,
    task/run completion and the notice therefore commit or roll back together.
    Manual tasks never send an automatic daily notice.
    """
    if task.trigger not in {"schedule", "backfill"}:
        return None
    run = session.scalar(select(ScheduleRun).where(ScheduleRun.task_id == task.id,
        ScheduleRun.tenant_id == task.tenant_id, ScheduleRun.store_id == task.store_id,
        ScheduleRun.source_scope_id == task.source_scope_id).with_for_update())
    if run is None:
        return None
    if task.status in {"queued", "running"}:
        run.state = "QUEUED" if task.status == "queued" else "RUNNING"
        return run
    if task.status not in TERMINAL:
        return run
    report = None
    if task.status in {"succeeded", "partial"}:
        try:
            report_id = UUID(str((task.result_ref or {}).get("report_id")))
        except (TypeError, ValueError, AttributeError):
            report_id = None
        if report_id:
            report = session.scalar(select(DailyReport).where(DailyReport.id == report_id,
                DailyReport.task_id == task.id, DailyReport.tenant_id == task.tenant_id,
                DailyReport.store_id == task.store_id, DailyReport.source_scope_id == task.source_scope_id,
                DailyReport.business_date == run.business_date))
    delivered = report is not None
    run.state = "DELIVERED" if delivered else "FAILED"
    kind = "DAILY_REPORT_READY" if delivered else "DAILY_REPORT_FAILED"
    source = session.get(SourceScope, task.source_scope_id)
    prefix = "演示日报" if source.provider_environment == "LOCAL_MOCK" else "经营日报"
    title = f"{prefix}已生成（{run.business_date}）" if delivered else f"{prefix}生成失败（{run.business_date}），请查看任务"
    if delivered and task.status == "partial":
        title += " · 部分数据"
    recipients = session.scalars(select(Membership.id).join(User, User.id == Membership.user_id).where(
        Membership.tenant_id == task.tenant_id, Membership.store_id == task.store_id,
        Membership.role == "OWNER", Membership.status == "ACTIVE", User.status == "ACTIVE")).all()
    for member_id in recipients:
        key = f"daily-report:{run.id}"
        notice = session.scalar(select(Notification).where(Notification.tenant_id == task.tenant_id,
            Notification.store_id == task.store_id, Notification.recipient_membership_id == member_id,
            Notification.dedupe_key == key))
        if notice is None:
            session.add(Notification(tenant_id=task.tenant_id, store_id=task.store_id, source_scope_id=task.source_scope_id,
                schedule_run_id=run.id, recipient_membership_id=member_id, notification_type=kind,
                report_id=report.id if report else None, task_id=task.id, dedupe_key=key, title=title))
        elif notice.task_id != task.id or notice.notification_type != kind:
            # A deliberate retry updates the same daily notice rather than sending
            # another one. The source remains the one locked by the schedule run.
            notice.task_id, notice.report_id, notice.notification_type = task.id, report.id if report else None, kind
            notice.title, notice.read_at = title, None
    session.flush()
    return run


def retry_schedule_run(session, run_id):
    """Explicit retry of a failed delivery, retaining its original source/day.

    This does not run automatically every tick. Replaying a request while its
    replacement is queued/running returns that same run without another task.
    """
    original = session.get(ScheduleRun, run_id)
    if original is None:
        raise ValueError("Scheduled delivery does not exist")
    source = session.get(SourceScope, original.source_scope_id)
    connection = session.scalar(select(PlatformConnection).where(PlatformConnection.id == source.connection_id)
        .with_for_update().execution_options(populate_existing=True))
    session.scalar(select(ReportSchedule).where(ReportSchedule.id == original.schedule_id).with_for_update())
    run = session.scalar(select(ScheduleRun).where(ScheduleRun.id == run_id)
        .with_for_update().execution_options(populate_existing=True))
    if run.state in {"QUEUED", "RUNNING"}:
        return run
    if run.state != "FAILED":
        raise ValueError("A delivered schedule cannot be retried automatically")
    actor = _owner(session, run.tenant_id, run.store_id)
    if actor is None:
        raise ValueError("An active store Owner is required")
    previous = session.get(TaskRow, run.task_id)
    task = enqueue(session, actor, connection, source, "sync_store", dict(previous.input_snapshot), "backfill",
                   binding_version=run.binding_version, mode_version=run.mode_version)
    task.parent_task_id = previous.id
    run.task_id, run.state = task.id, "QUEUED"
    run.actual_enqueued_at = _clock(session, None)
    session.flush()
    return run
