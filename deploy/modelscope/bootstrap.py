"""Bounded database startup, locked Alembic, then business bootstrap."""
from __future__ import annotations

import os
import subprocess
import sys
import time
import traceback
from pathlib import Path

import psycopg
from psycopg import sql
from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool


SUPERVISOR = ["/usr/bin/supervisorctl", "-c", "/app/deploy/modelscope/supervisord.conf"]
MIGRATION_LOCK = 72950420


def ensure_embedded_database() -> None:
    if os.environ.get("DATABASE_MODE") != "embedded":
        return
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        result = subprocess.run(["runuser", "-u", "postgres", "--", "/usr/lib/postgresql/15/bin/pg_isready",
                                 "-h", "/run/zaozhanggui-pg", "-d", "postgres"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if result.returncode == 0:
            break
        time.sleep(1)
    else:
        raise RuntimeError("内置 PostgreSQL 未在 60 秒内就绪")
    # Peer auth is reachable only through the postgres-owned 0700 socket directory.
    subprocess.run(["runuser", "-u", "postgres", "--", sys.executable, __file__, "--provision"], check=True)


def provision() -> None:
    user, db_name, password = (os.environ[key] for key in ("POSTGRES_USER", "POSTGRES_DB", "POSTGRES_PASSWORD"))
    with psycopg.connect(host="/run/zaozhanggui-pg", dbname="postgres", user="postgres", autocommit=True) as connection:
        role = connection.execute("SELECT rolsuper, rolcreatedb, rolcreaterole FROM pg_roles WHERE rolname = %s", (user,)).fetchone()
        if role is None:
            connection.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {} NOSUPERUSER NOCREATEDB NOCREATEROLE").format(sql.Identifier(user), sql.Literal(password)))
        elif any(role):
            raise RuntimeError("已有应用角色具备集群管理权限，拒绝启动")
        # Existing role passwords are intentionally left unchanged.
        owner = connection.execute("SELECT pg_get_userbyid(datdba) FROM pg_database WHERE datname = %s", (db_name,)).fetchone()
        if owner is None:
            connection.execute(sql.SQL("CREATE DATABASE {} OWNER {} ENCODING 'UTF8'").format(sql.Identifier(db_name), sql.Identifier(user)))
        elif owner[0] != user:
            raise RuntimeError("已有数据库所有者与 POSTGRES_USER 不符，拒绝接管")


def start() -> None:
    ensure_embedded_database()
    engine = create_engine(os.environ["DATABASE_URL"], poolclass=NullPool, connect_args={"connect_timeout": 5})
    deadline = time.monotonic() + 60
    while True:
        try:
            with engine.connect() as connection:
                connection.execute(text("SELECT 1"))
            break
        except Exception:
            if time.monotonic() >= deadline:
                raise RuntimeError("数据库认证或网络检查超过 60 秒；已有密码不会由启动器自动重置") from None
            time.sleep(1)
    from alembic import command
    from alembic.config import Config
    with engine.connect() as connection:
        while not connection.execute(text("SELECT pg_try_advisory_lock(:key)"), {"key": MIGRATION_LOCK}).scalar_one():
            connection.rollback()
            if time.monotonic() >= deadline:
                raise RuntimeError("等待数据库迁移锁超时")
            time.sleep(1)
        connection.commit()
        try:
            connection.execute(text("SET statement_timeout = '120s'"))
            connection.execute(text("SET lock_timeout = '15s'"))
            connection.commit()
            config = Config("/app/backend/alembic.ini")
            config.set_main_option("script_location", "/app/backend/alembic")
            config.attributes["connection"] = connection
            command.upgrade(config, "head")
            connection.commit()
        finally:
            connection.rollback()
            connection.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": MIGRATION_LOCK})
            connection.commit()
    engine.dispose()
    from app.config import get_settings
    from app.db import SessionLocal
    from app.services.bootstrap import initialize
    initialize(SessionLocal, get_settings(), reset_mock=True)
    print("[startup] 迁移和身份初始化完成；启动 API 与 Worker，Mock 数据由 Worker 处理", flush=True)
    media_storage_ready = False
    try:
        import pwd
        from media_runtime import prepare_media_directory
        app_user = pwd.getpwnam("zaozhanggui")
        media_storage_ready = prepare_media_directory(os.environ, owner=(app_user.pw_uid, app_user.pw_gid)) is not None
    except (ValueError, OSError):
        print("[startup] 媒体目录未就绪，媒体 Worker 不启动；经营服务继续启动，请检查内容创作状态", flush=True)
    subprocess.run(SUPERVISOR + ["start", "api", "worker"], check=True, timeout=20)
    if media_storage_ready:
        try:
            subprocess.run(SUPERVISOR + ["start", "media-worker"], check=True, timeout=20)
        except subprocess.SubprocessError:
            print("[startup] 媒体 Worker 启动失败，请检查媒体日志；经营服务保持运行", flush=True)


if __name__ == "__main__":
    try:
        if "--provision" in sys.argv:
            provision()
        else:
            start()
    except Exception as exc:
        # DB exceptions may contain SQL bind values; never print their text.
        print(f"[startup] 数据库初始化失败（{type(exc).__name__}）；检查配置、卷权限、连接与迁移，未自动清库", file=sys.stderr, flush=True)
        frames = traceback.extract_tb(exc.__traceback__)
        if frames:
            locations = [f"{Path(frame.filename).name}:{frame.lineno}" for frame in frames if not frame.filename.startswith("<")]
            print(f"[startup] 故障调用链：{' > '.join(locations[-12:])}", file=sys.stderr, flush=True)
        if "--provision" not in sys.argv:
            subprocess.run(SUPERVISOR + ["shutdown"], check=False, timeout=10)
        sys.exit(1)
