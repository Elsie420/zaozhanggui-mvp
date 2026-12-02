"""Run isolated UI acceptance against the existing disposable test PostgreSQL.

Secrets stay in process environment and are never printed or included in reports.
Only the new localhost:7861 server and a new independent database are touched.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import secrets
import signal
import socket
import subprocess
import sys
import time
import urllib.request
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
QA = ROOT / "docs" / "qa"
CONTAINER = "zaozhanggui-test-db"
ORIGIN = "http://localhost:7861"


def main() -> int:
    QA.mkdir(parents=True, exist_ok=True)
    with socket.socket() as probe:
        if probe.connect_ex(("127.0.0.1", 7861)) == 0:
            raise RuntimeError("Port 7861 is occupied; refusing to replace it")
    inspection = subprocess.run(["docker", "inspect", CONTAINER], check=True, capture_output=True, text=True)
    container = json.loads(inspection.stdout)[0]
    database_env = dict(item.split("=", 1) for item in container["Config"]["Env"] if "=" in item)
    db_user = database_env.get("POSTGRES_USER", "postgres")
    db_password = database_env["POSTGRES_PASSWORD"]
    db_admin = database_env.get("POSTGRES_DB", db_user)
    db_name = "zzg_browserqa_" + uuid4().hex[:12]

    import psycopg
    from psycopg import sql
    from sqlalchemy import URL

    with psycopg.connect(host="127.0.0.1", port=55432, dbname=db_admin, user=db_user, password=db_password, autocommit=True) as connection:
        connection.execute(sql.SQL("CREATE DATABASE {} ENCODING 'UTF8'").format(sql.Identifier(db_name)))
    runtime_env = os.environ.copy()
    runtime_env.update({
        "PYTHONPATH": str(ROOT / "backend"),
        "PYTHONIOENCODING": "utf-8",
        "APP_ENV": "development",
        "APP_PUBLIC_ORIGIN": ORIGIN,
        "DATABASE_MODE": "external",
        "DATABASE_URL": URL.create("postgresql+psycopg", username=db_user, password=db_password, host="127.0.0.1", port=55432, database=db_name).render_as_string(hide_password=False),
        "SESSION_SECRET": secrets.token_urlsafe(48),
        "BOOTSTRAP_OWNER_LOGIN": "browserqa_owner",
        "BOOTSTRAP_OWNER_PASSWORD": secrets.token_urlsafe(24),
        "BOOTSTRAP_ADMIN_LOGIN": "browserqa_admin",
        "BOOTSTRAP_ADMIN_PASSWORD": secrets.token_urlsafe(24),
        "STATIC_FILES_DIR": str(ROOT / "frontend" / "dist"),
        "FIXTURES_DIR": str(ROOT / "docs" / "contracts" / "douyin"),
        "DEMO_ONLY": "true",
        "MOCK_ENABLED": "true",
        "LLM_PROVIDER": "stub",
    })
    runtime_env["ZZG_TEST_LOGIN"] = runtime_env["BOOTSTRAP_OWNER_LOGIN"]
    runtime_env["ZZG_TEST_PASSWORD"] = runtime_env["BOOTSTRAP_OWNER_PASSWORD"]
    os.environ.update(runtime_env)
    sys.path.insert(0, str(ROOT / "backend"))
    from alembic import command
    from alembic.config import Config
    from app.config import get_settings
    from app.db import SessionLocal
    from app.services.bootstrap import initialize

    migration = Config(str(ROOT / "backend" / "alembic.ini"))
    migration.set_main_option("script_location", str(ROOT / "backend" / "alembic"))
    command.upgrade(migration, "head")
    initialize(SessionLocal, get_settings())
    print("Isolated browser QA database initialized; starting only localhost:7861", flush=True)
    children = []
    logs = []
    try:
        for name, args in [
            ("api", ["-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "7861"]),
            ("worker", ["-m", "app.worker", "--poll-seconds", "0.2"]),
        ]:
            logfile = (QA / f"{name}-browser-qa.log").open("w", encoding="utf-8")
            logs.append(logfile)
            children.append(subprocess.Popen([sys.executable, *args], cwd=ROOT, env=runtime_env, stdout=logfile, stderr=subprocess.STDOUT,
                                             creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0))
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            if any(child.poll() is not None for child in children):
                raise RuntimeError("Acceptance service exited during startup; inspect QA service logs")
            try:
                response = urllib.request.urlopen(ORIGIN + "/health/ready", timeout=2)
                if response.status == 200:
                    break
            except OSError:
                time.sleep(0.3)
        else:
            raise RuntimeError("Acceptance service did not become ready within 30 seconds")
        result = subprocess.run(["node", str(ROOT / "frontend" / "scripts" / "browser-smoke.cjs")], cwd=ROOT, env=runtime_env)
        return result.returncode
    finally:
        for child in reversed(children):
            if child.poll() is None:
                child.terminate()
        for child in children:
            try:
                child.wait(timeout=15)
            except subprocess.TimeoutExpired:
                child.kill()
        for logfile in logs:
            logfile.close()
        print("Isolated QA services stopped; existing deployments were not touched", flush=True)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        # Database exception text can include connection credentials or SQL values.
        print(f"Isolated QA setup failed ({type(exc).__name__}); no secret values were printed", file=sys.stderr)
        sys.exit(1)
