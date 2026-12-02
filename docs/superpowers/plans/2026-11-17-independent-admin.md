# Independent Administrator Implementation Plan

> **For agentic workers:** Execute the tasks inline in this authorized session, in order. Each checkbox is a verification checkpoint.

**Goal:** Add an isolated admin login and read-only runtime status page while retaining the Owner account and its business permissions.

**Architecture:** Reuse the existing `ADMIN` system role and null-scope `ADMIN` auth session in the PostgreSQL schema. Initialize configured credentials idempotently, enforce separate Owner/Admin access at authentication boundaries, and route the frontend by the session role.

**Tech Stack:** FastAPI, SQLAlchemy, PostgreSQL 15, pytest, React, TypeScript, Vite, Docker Compose.

---

## Files and responsibilities

- `backend/app/identity.py`: authenticate Owner and Admin sessions separately, issue role-specific sessions, preserve CSRF and Origin checks.
- `backend/app/services/bootstrap.py`: provision `owner/owner123` and `admin/admin123` without creating Owner data for the administrator or changing a matching hash on restart.
- `backend/app/main.py`: expose an Admin-only runtime status endpoint and allow either role to restore/logout.
- `backend/app/config.py`, `deploy/modelscope/runtime.py`, `.env.example`, `README.md`: configure both initial accounts without imposing the rejected 12-character policy.
- `backend/tests/test_business_flow.py`: verify seed, login, role isolation, status access, Owner compatibility, and repeated initialization.
- `frontend/src/types.ts`, `api.ts`, `App.tsx`, `pages/LoginPage.tsx`, `pages/AdminStatusPage.tsx`, `styles.css`: type roles, route Admin sessions to a read-only page, avoid Owner API calls, and show runtime state.
- `.env`: set the local container's explicit Owner and Admin bootstrap credentials while preserving unrelated secrets.

## Task 1: Backend role isolation and provisioning

- [ ] Add integration tests for Admin and Owner credentials, status authorization, and blocked cross-role API calls.
- [ ] Run the new tests and confirm they fail on the missing Admin behavior.
- [ ] Implement Admin/Owner session creation and validation without schema changes.
- [ ] Make bootstrap provision both accounts and update only mismatching password hashes.
- [ ] Re-run the focused integration tests and the complete backend suite.

## Task 2: Read-only runtime status API

- [ ] Add tests proving Admin can fetch readiness while Owner cannot.
- [ ] Add `/api/v1/admin/status` guarded by an Admin session, returning only app/demo/readiness flags.
- [ ] Verify the response contains no secret, connection string, or business records.

## Task 3: Frontend role routing and admin page

- [ ] Add client tests for the admin status endpoint and role-aware session shape.
- [ ] Update the login form copy to accept Owner or Admin credentials.
- [ ] Prevent the business data refresh effect from running for Admin sessions.
- [ ] Add a read-only status page with refresh and logout controls.
- [ ] Run frontend tests and production build.

## Task 4: Deployment defaults and local verification

- [ ] Add demo defaults `owner/owner123` and `admin/admin123`; remove only account-password length enforcement, retaining database/session secret requirements.
- [ ] Update the local `.env` values for these two bootstrap accounts without printing or altering other secret values.
- [ ] Run backend tests, frontend tests/build, and runtime config validation.
- [ ] Rebuild/restart the existing local container if Docker access is available; verify login, role separation, status page, and the Owner business API at `http://localhost:7860`.
