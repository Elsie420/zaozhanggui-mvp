import argparse
import time
import signal
import threading

from .db import SessionLocal
from .repositories import SqlAlchemyTaskRepository, TaskRepository
from .config import get_settings
from .runtime.executor import process_one
from .runtime.queue import register_worker
from .runtime.scheduler import enqueue_due
from .models import WorkerHeartbeat
from .services.common import now


def run_once(repository: TaskRepository) -> bool:
    task = repository.claim_next()
    if task is None:
        return False
    repository.complete(task.task_id, f"Deterministic result for: {task.goal}")
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the Agent task worker")
    parser.add_argument("--once", action="store_true", help="process at most one queued task")
    parser.add_argument("--poll-seconds", type=float, default=1.0)
    args = parser.parse_args()
    settings = get_settings()
    settings.validate_runtime()
    with SessionLocal.begin() as session:
        worker_id = register_worker(session)

    if args.once:
        process_one(SessionLocal, settings, worker_id)
        return

    stopping = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stopping.set())
    signal.signal(signal.SIGINT, lambda *_: stopping.set())
    next_schedule_tick = 0.0
    try:
        while not stopping.is_set():
            if time.monotonic() >= next_schedule_tick:
                with SessionLocal.begin() as session:
                    enqueue_due(session)
                next_schedule_tick = time.monotonic() + 15
            if not process_one(SessionLocal, settings, worker_id):
                stopping.wait(max(0.1,args.poll_seconds))
    finally:
        with SessionLocal.begin() as session:
            worker = session.get(WorkerHeartbeat,worker_id)
            worker.status,worker.heartbeat_at = "STOPPED",now()


if __name__ == "__main__":
    main()
