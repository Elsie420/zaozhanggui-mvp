from fastapi.testclient import TestClient

from app.main import app


def test_anonymous_task_creation_is_closed():
    client = TestClient(app)

    response = client.post("/api/v1/tasks", json={"goal": "Run the deterministic demo"})

    assert response.status_code in (404, 405)


def test_task_lookup_requires_authentication():
    client = TestClient(app)

    response = client.get("/api/v1/tasks/00000000-0000-0000-0000-000000000000")

    assert response.status_code == 401


def test_live_health_check_is_available():
    client = TestClient(app)

    response = client.get("/health/live")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
