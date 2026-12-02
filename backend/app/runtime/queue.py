from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID, uuid4

from sqlalchemy import and_, case, func, or_, select

from ..models import (SourceScope, SyncBatch, SyncPartition, TaskEvent, TaskRow,
                      TaskRun, WorkerHeartbeat)
from ..services.common import now, scope_values

CAPABILITIES = ["check_connection", "sync_store", "build_daily_report", "propose_package", "agent_turn"]
TERMINAL = {"succeeded", "partial", "failed", "blocked", "cancelled", "timed_out"}
RUN_STATUS = {"succeeded": "SUCCEEDED", "partial": "PARTIAL", "failed": "FAILED",
              "blocked": "FAILED", "cancelled": "CANCELLED", "timed_out": "TIMED_OUT"}


class LostLease(RuntimeError):
    pass


@dataclass(frozen=True)
class Lease:
    task_id: UUID
    run_id: UUID
    worker_id: UUID
    version: int


def register_worker(session, *, instance_key=None):
    worker = WorkerHeartbeat(id=uuid4(), instance_key=instance_key or str(uuid4()), deployment_version="mvp-2026-11-17",
                             started_at=now(), heartbeat_at=now(), status="RUNNING", capabilities=CAPABILITIES)
    session.add(worker)
    session.flush()
    return worker.id


def event(session, task, event_type, message, **extra):
    task.last_event_seq += 1
    session.add(TaskEvent(tenant_id=task.tenant_id, store_id=task.store_id, source_scope_id=task.source_scope_id,
                          task_id=task.id, event_seq=task.last_event_seq, event_type=event_type,
                          payload={"message": message, **extra}))


def enqueue(session, actor, connection, source, task_type, payload, trigger="manual", *,
            binding_version=None, mode_version=None):
    from ..platforms.registry import context_for
    task = TaskRow(id=uuid4(), request_id=uuid4(), goal={"sync_store":"同步并生成经营日报", "propose_package":"测算套餐建议", "check_connection":"检查平台商家连接", "agent_turn":"执行小灶对话"}.get(task_type,"生成经营日报"),
                   status="queued", **scope_values(actor, source.id if source else None), task_type=task_type,
                   connection_id=connection.id, binding_version=binding_version if binding_version is not None else connection.binding_version,
                   mode_version=mode_version if mode_version is not None else connection.mode_version,
                   requested_by=None if trigger in {"schedule", "backfill"} else actor.user_id, trigger=trigger,
                   input_snapshot=payload, checkpoint={}, rule_version="2026-11-17.r1", contract_version=source.contract_version if source else context_for(connection.platform)["contract_version"],
                   execution_timeout_seconds=180, not_before=now(), attempt_count=0, takeover_count=0,
                   lease_version=0, last_event_seq=0, tool_call_limit=200, tool_calls_used=0)
    session.add(task)
    session.flush()
    event(session, task, "QUEUED", "任务已入队")
    return task


def yield_task(session, lease, *, delay_seconds=0):
    """Release a parent worker slot while a durable child task is running."""
    from datetime import timedelta
    task, run, clock, _ = _valid_lease(session, lease)
    run.status, run.finished_at, run.lease_expires_at = "LOST_LEASE", clock, clock
    task.status = "queued"
    task.lease_owner = task.lease_expires_at = task.heartbeat_at = None
    task.not_before = clock + timedelta(seconds=delay_seconds)
    event(session, task, "WAITING_CHILDREN", "等待已提交业务任务")


def task_json(task):
    return {"task_id": str(task.id), "task_type": task.task_type, "status": task.status,
            "source_scope_id": str(task.source_scope_id) if task.source_scope_id else None,
            "progress": task.checkpoint or {}, "result": task.result_ref,
            "error": {"code": task.error_code, "message": task.error_message} if task.error_code else None,
            "created_at": str(task.created_at), "updated_at": str(task.updated_at)}


def _scheduled_state(session, task):
    # Deferred import keeps the scheduler's enqueue dependency acyclic.
    from .scheduler import record_delivery
    record_delivery(session, task)


def _close(session, task, clock, status, *, run=None, result=None, error=None):
    task.status, task.result_ref, task.lease_expires_at = status, result, clock
    task.error_code, task.error_message = error or (None, None)
    if run is not None and run.status == "RUNNING":
        run.status, run.finished_at, run.lease_expires_at = RUN_STATUS[status], clock, clock
        run.error_code = task.error_code
    event(session, task, "FINISHED", "任务完成" if status == "succeeded" else
          (error[1] if error else "已交付部分结果"), status=status, result=result)
    _scheduled_state(session, task)
    return task


def claim(session, worker_id, task_id=None):
    clock = session.scalar(select(func.clock_timestamp()))
    worker = session.get(WorkerHeartbeat, worker_id)
    if worker is None or worker.status != "RUNNING":
        raise ValueError("A running registered worker is required")
    worker.heartbeat_at = clock
    candidates = select(TaskRow).where(TaskRow.task_type.in_(CAPABILITIES),
        or_(and_(TaskRow.status == "queued", or_(TaskRow.not_before <= clock, TaskRow.cancel_requested_at.is_not(None))),
            and_(TaskRow.status == "running", or_(TaskRow.lease_expires_at <= clock,
                TaskRow.deadline_at <= clock, TaskRow.cancel_requested_at.is_not(None)))))
    if task_id:
        candidates = candidates.where(TaskRow.id == task_id)
    rows = session.scalars(candidates.order_by(case((TaskRow.task_type == "agent_turn", 1), else_=0), TaskRow.created_at).limit(20)).all()
    for candidate in rows:
        # Consistent source -> task lock order; no network call holds this transaction.
        if candidate.source_scope_id:
            source = session.scalar(select(SourceScope).where(SourceScope.id == candidate.source_scope_id).with_for_update(skip_locked=True))
            if source is None:
                continue
        task = session.scalar(select(TaskRow).where(TaskRow.id == candidate.id).with_for_update(skip_locked=True).execution_options(populate_existing=True))
        if not task or task.status not in ("queued", "running"):
            continue
        clock = session.scalar(select(func.clock_timestamp()))
        previous = session.scalar(select(TaskRun).where(TaskRun.task_id == task.id,
            TaskRun.lease_version == task.lease_version).with_for_update().execution_options(populate_existing=True))
        if task.cancel_requested_at:
            _close(session, task, clock, "cancelled", run=previous, error=("TASK_CANCELLED", "任务已取消"))
            continue
        if task.deadline_at and task.deadline_at <= clock:
            _close(session, task, clock, "timed_out", run=previous, error=("DEADLINE_EXCEEDED", "任务已达到总执行期限"))
            continue
        if task.status == "queued" and task.not_before > clock:
            continue
        if task.status == "running" and task.lease_expires_at > clock:
            continue
        if task.status == "running" and task.takeover_count >= 2:
            _close(session, task, clock, "timed_out", run=previous, error=("TAKEOVER_LIMIT", "任务中断后已达到接管次数上限"))
            continue
        if task.task_type == "sync_store":
            busy = session.scalar(select(TaskRow.id).where(TaskRow.source_scope_id == task.source_scope_id,
                TaskRow.id != task.id, TaskRow.task_type == "sync_store", TaskRow.status == "running",
                TaskRow.lease_expires_at > clock, TaskRow.deadline_at > clock).limit(1))
            if busy:
                continue
        if task.status == "running":
            if previous and previous.status == "RUNNING":
                previous.status, previous.finished_at = "LOST_LEASE", clock
            task.takeover_count += 1
        task.status = "running"
        task.attempt_count += 1
        task.lease_version += 1
        task.lease_owner = worker_id
        task.deadline_at = task.deadline_at or clock + timedelta(seconds=task.execution_timeout_seconds)
        task.lease_expires_at = min(clock + timedelta(seconds=60), task.deadline_at)
        task.heartbeat_at = clock
        run = TaskRun(id=uuid4(), tenant_id=task.tenant_id, store_id=task.store_id, source_scope_id=task.source_scope_id,
                      task_id=task.id, attempt_no=task.attempt_count, worker_id=worker_id, lease_version=task.lease_version,
                      status="RUNNING", started_at=clock, deadline_at=task.deadline_at, heartbeat_at=clock,
                      lease_expires_at=task.lease_expires_at)
        session.add(run)
        session.flush()
        partitions = session.scalars(select(SyncPartition).join(SyncBatch, SyncPartition.batch_id == SyncBatch.id)
            .where(SyncBatch.task_id == task.id).order_by(SyncPartition.id).with_for_update(of=SyncPartition)).all()
        for partition in partitions:
            partition.task_run_id, partition.lease_version = run.id, task.lease_version
            partition.lease_expires_at = task.lease_expires_at
        event(session, task, "RUNNING", "开始执行" if task.attempt_count == 1 else "已恢复中断任务")
        _scheduled_state(session, task)
        session.flush()
        return Lease(task.id, run.id, worker_id, task.lease_version)
    return None


def _valid_lease(session, lease):
    # Scalar columns bypass the Session identity map without discarding pending,
    # already-fenced checkpoint/budget changes in the caller's transaction.
    state = session.execute(select(TaskRow.status, TaskRow.lease_owner, TaskRow.lease_version,
        TaskRow.lease_expires_at, TaskRow.deadline_at, TaskRow.cancel_requested_at)
        .where(TaskRow.id == lease.task_id).with_for_update()).one_or_none()
    clock = session.scalar(select(func.clock_timestamp()))
    if (state is None or state.status != "running" or state.lease_owner != lease.worker_id or state.lease_version != lease.version
            or not state.lease_expires_at or state.lease_expires_at <= clock or not state.deadline_at or state.deadline_at <= clock):
        raise LostLease("Task execution lease is no longer valid")
    if state.cancel_requested_at:
        raise LostLease("Task cancellation requested")
    run_state = session.execute(select(TaskRun.task_id, TaskRun.worker_id, TaskRun.lease_version, TaskRun.status)
        .where(TaskRun.id == lease.run_id).with_for_update()).one_or_none()
    if (run_state is None or run_state.task_id != lease.task_id or run_state.worker_id != lease.worker_id
            or run_state.lease_version != lease.version or run_state.status != "RUNNING"):
        raise LostLease("Task run does not own the current execution lease")
    task, run = session.get(TaskRow, lease.task_id), session.get(TaskRun, lease.run_id)
    if task.status != "running" or run.status != "RUNNING":
        raise LostLease("Task execution has already finished")
    return task, run, clock, state.deadline_at


def fenced(session, lease):
    return _valid_lease(session, lease)[0]


def renew(session, lease):
    task, run, clock, deadline = _valid_lease(session, lease)
    task.heartbeat_at, task.lease_expires_at = clock, min(clock+timedelta(seconds=60), deadline)
    run.heartbeat_at, run.lease_expires_at = clock, task.lease_expires_at
    session.get(WorkerHeartbeat, lease.worker_id).heartbeat_at = clock


def finish(session, lease, status, result=None, error=None):
    if status not in TERMINAL:
        raise ValueError("Task finish requires a terminal status")
    task, run, clock, _ = _valid_lease(session, lease)
    return _close(session, task, clock, status, run=run, result=result, error=error)
