# Agent Application Framework Skeleton Implementation Plan

> **For agentic workers:** Implement this plan task by task with test-first verification. Git commits are optional because this workspace is intentionally not a Git repository.

**Goal:** Create a locally runnable Agent application skeleton with a FastAPI API, PostgreSQL-backed task lifecycle, deterministic Worker stub, React frontend, Docker Compose, and configuration boundaries for later business code.

**Architecture:** The API accepts tasks and returns `202` with a task identifier. PostgreSQL stores task state, and the Worker claims queued tasks and completes a deterministic stub execution. The frontend submits a task and polls its status. The model provider remains an interface boundary; no real provider call or business tool is included in this slice.

**Tech Stack:** Python 3.11, FastAPI, SQLAlchemy, Alembic, PostgreSQL 15, React, TypeScript, Vite, Docker Compose.

---

### Task 1: Backend package and configuration boundary

**Files:**
- Create: `backend/pyproject.toml`
- Create: `backend/app/__init__.py`
- Create: `backend/app/config.py`
- Create: `backend/tests/test_config.py`

- [ ] **Step 1: Write the failing configuration test**

Assert that settings read `APP_ENV`, `DATABASE_URL`, `LLM_PROVIDER`, `LLM_MODEL`, and token/cost budgets from environment variables, while the API key is represented as a secret value.

- [ ] **Step 2: Run the test and confirm it fails because the package does not exist**

Run: `python -m pytest backend/tests/test_config.py -q`

- [ ] **Step 3: Add the minimal package and settings class**

Use `pydantic-settings` and expose one cached `get_settings()` function. Do not log or stringify the API key.

- [ ] **Step 4: Run the test and confirm it passes**

Run: `python -m pytest backend/tests/test_config.py -q`

### Task 2: Task domain, persistence, and API contract

**Files:**
- Create: `backend/app/db.py`
- Create: `backend/app/models.py`
- Create: `backend/app/schemas.py`
- Create: `backend/app/repositories.py`
- Create: `backend/app/main.py`
- Create: `backend/tests/test_tasks_api.py`

- [ ] **Step 1: Write failing API tests**

Cover `GET /health/live`, `POST /api/v1/tasks` returning `202` and a `task_id`, and `GET /api/v1/tasks/{task_id}` returning the queued task. Use an in-memory repository dependency for tests.

- [ ] **Step 2: Run the tests and confirm the expected missing-module failure**

Run: `python -m pytest backend/tests/test_tasks_api.py -q`

- [ ] **Step 3: Implement the task schemas, repository protocol, and FastAPI routes**

The create route validates a non-empty goal, stores status `queued`, and returns a stable response shape with `request_id`, `task_id`, `status`, and `created_at`. The query route returns `404` for an unknown task.

- [ ] **Step 4: Run the API tests and confirm they pass**

Run: `python -m pytest backend/tests/test_tasks_api.py -q`

### Task 3: PostgreSQL migration and deterministic Worker

**Files:**
- Create: `backend/alembic.ini`
- Create: `backend/alembic/env.py`
- Create: `backend/alembic/versions/0001_create_tasks.py`
- Create: `backend/app/worker.py`
- Create: `backend/tests/test_worker.py`

- [ ] **Step 1: Write the failing Worker claim test**

Assert that one queued task is claimed once, moves to `running`, and the deterministic stub marks it `succeeded` with a result summary. A second claim cannot process the same task.

- [ ] **Step 2: Run the test and confirm it fails before the Worker exists**

Run: `python -m pytest backend/tests/test_worker.py -q`

- [ ] **Step 3: Implement the repository claim/complete operations and Worker loop**

Use PostgreSQL row locking with `FOR UPDATE SKIP LOCKED` for production claims. Keep the deterministic executor separate from the future `AgentRuntime` and `LLMProvider` interfaces.

- [ ] **Step 4: Run the Worker tests and migration syntax checks**

Run: `python -m pytest backend/tests/test_worker.py -q` and `python -m compileall backend/app backend/alembic`

### Task 4: Frontend task submission shell

**Files:**
- Create: `frontend/package.json`
- Create: `frontend/tsconfig.json`
- Create: `frontend/vite.config.ts`
- Create: `frontend/index.html`
- Create: `frontend/src/main.tsx`
- Create: `frontend/src/App.tsx`
- Create: `frontend/Dockerfile`
- Create: `frontend/nginx.conf`

- [ ] **Step 1: Define the frontend package and API client types**

Use React and TypeScript. The first screen submits a goal, displays the returned task ID/status, and polls the task endpoint until a terminal status.

- [ ] **Step 2: Run the TypeScript build and confirm the initial missing-dependency failure if dependencies are absent**

Run: `npm install` followed by `npm run build` from `frontend`.

- [ ] **Step 3: Add the minimal React screen and production Nginx configuration**

Proxy `/api` to the `api` Compose service and serve the compiled SPA from Nginx.

- [ ] **Step 4: Run `npm run build` and confirm it succeeds**

Run: `npm run build` from `frontend`.

### Task 5: Compose environment and developer documentation

**Files:**
- Create: `docker-compose.yml`
- Create: `backend/Dockerfile`
- Create: `.env.example`
- Create: `README.md`
- Create: `.gitignore`

- [ ] **Step 1: Add Compose services**

Define `db`, `migrate`, `api`, `worker`, and `frontend`. Use PostgreSQL health checks, migration completion conditions, a named database volume, and shared model configuration variables for API and Worker.

- [ ] **Step 2: Validate Compose configuration**

Run: `docker compose --env-file .env.example config`

- [ ] **Step 3: Add the first-run instructions**

Document copying `.env.example` to `.env`, starting with `docker compose up --build`, opening the frontend, and stopping services without deleting the database volume.

### Task 6: End-to-end smoke verification

**Files:**
- Modify: `README.md`

- [ ] **Step 1: Run backend tests and frontend build**

Run: `python -m pytest backend/tests -q` and `npm run build` from `frontend`.

- [ ] **Step 2: Start Compose and check health endpoints**

Run: `docker compose up --build -d`, then query `/health/live` and `/health/ready`.

- [ ] **Step 3: Submit one deterministic task and verify completion**

Create a task through the API, poll its status, and confirm the Worker writes a successful deterministic result.

- [ ] **Step 4: Stop the stack while retaining the database volume**

Run: `docker compose down` and document the separate destructive reset command `docker compose down -v`.
