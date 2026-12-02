from uuid import uuid4

from app.repositories import InMemoryTaskRepository
from app.worker import run_once


def test_worker_claims_and_completes_one_task_once():
    repository = InMemoryTaskRepository()
    task = repository.create("Prepare the demo result", uuid4())

    assert run_once(repository) is True
    completed = repository.get(task.task_id)
    assert completed is not None
    assert completed.status == "succeeded"
    assert completed.result == "Deterministic result for: Prepare the demo result"

    assert run_once(repository) is False
