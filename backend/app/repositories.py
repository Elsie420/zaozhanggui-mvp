from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Protocol
from uuid import UUID, uuid4

from sqlalchemy import select

from .models import TaskRow


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class TaskRecord:
    task_id: UUID
    request_id: UUID
    goal: str
    status: str
    result: str | None
    created_at: datetime
    updated_at: datetime


class TaskRepository(Protocol):
    def create(self, goal: str, request_id: UUID) -> TaskRecord: ...

    def get(self, task_id: UUID) -> TaskRecord | None: ...

    def claim_next(self) -> TaskRecord | None: ...

    def complete(self, task_id: UUID, result: str) -> TaskRecord | None: ...


class InMemoryTaskRepository:
    def __init__(self) -> None:
        self._tasks: dict[UUID, TaskRecord] = {}

    def create(self, goal: str, request_id: UUID) -> TaskRecord:
        now = utc_now()
        task = TaskRecord(uuid4(), request_id, goal, "queued", None, now, now)
        self._tasks[task.task_id] = task
        return task

    def get(self, task_id: UUID) -> TaskRecord | None:
        return self._tasks.get(task_id)

    def claim_next(self) -> TaskRecord | None:
        for task in sorted(self._tasks.values(), key=lambda item: item.created_at):
            if task.status == "queued":
                task.status = "running"
                task.updated_at = utc_now()
                return task
        return None

    def complete(self, task_id: UUID, result: str) -> TaskRecord | None:
        task = self._tasks.get(task_id)
        if task is None:
            return None
        task.status = "succeeded"
        task.result = result
        task.updated_at = utc_now()
        return task


class SqlAlchemyTaskRepository:
    def __init__(self, session_factory) -> None:
        self._session_factory = session_factory

    @staticmethod
    def _to_record(row: TaskRow) -> TaskRecord:
        return TaskRecord(row.id, row.request_id, row.goal, row.status, row.result, row.created_at, row.updated_at)

    def create(self, goal: str, request_id: UUID) -> TaskRecord:
        with self._session_factory() as session:
            row = TaskRow(request_id=request_id, goal=goal, status="queued")
            session.add(row)
            session.commit()
            session.refresh(row)
            return self._to_record(row)

    def get(self, task_id: UUID) -> TaskRecord | None:
        with self._session_factory() as session:
            row = session.get(TaskRow, task_id)
            return self._to_record(row) if row else None

    def claim_next(self) -> TaskRecord | None:
        with self._session_factory() as session:
            row = session.scalar(
                select(TaskRow)
                .where(TaskRow.status == "queued")
                .order_by(TaskRow.created_at)
                .limit(1)
                .with_for_update(skip_locked=True)
            )
            if row is None:
                return None
            row.status = "running"
            row.updated_at = utc_now()
            session.commit()
            session.refresh(row)
            return self._to_record(row)

    def complete(self, task_id: UUID, result: str) -> TaskRecord | None:
        with self._session_factory() as session:
            row = session.get(TaskRow, task_id)
            if row is None:
                return None
            row.status = "succeeded"
            row.result = result
            row.updated_at = utc_now()
            session.commit()
            session.refresh(row)
            return self._to_record(row)
