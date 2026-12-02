"""Explicit operator backup/restore; passwords stay in child environment."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import os
from pathlib import Path
import subprocess
import sys

import psycopg
from sqlalchemy.engine import make_url


PG_BIN = "/usr/lib/postgresql/15/bin"


def database_environment() -> dict[str, str]:
    raw = os.environ.get("DATABASE_URL", "")
    # docker exec cannot inherit exports made later by the entrypoint process.
    if not raw and os.environ.get("DATABASE_MODE", "embedded") == "embedded":
        from sqlalchemy.engine import URL
        raw = URL.create("postgresql+psycopg", username=os.environ["POSTGRES_USER"], password=os.environ["POSTGRES_PASSWORD"],
                         host="127.0.0.1", port=5432, database=os.environ["POSTGRES_DB"]).render_as_string(hide_password=False)
    url = make_url(raw)
    if url.get_backend_name() != "postgresql" or not url.database:
        raise ValueError("需要有效的 PostgreSQL DATABASE_URL")
    environment = os.environ.copy()
    environment.update(PGHOST=url.host or "127.0.0.1", PGPORT=str(url.port or 5432),
                       PGDATABASE=url.database, PGUSER=url.username or "", PGPASSWORD=url.password or "",
                       PGCONNECT_TIMEOUT="10")
    for key in ("sslmode", "sslrootcert", "sslcert", "sslkey", "channel_binding"):
        if key in url.query:
            environment["PG" + key.upper()] = str(url.query[key])
    return environment


def connect(environment: dict[str, str]):
    kwargs = {"host": environment["PGHOST"], "port": environment["PGPORT"], "dbname": environment["PGDATABASE"],
              "user": environment["PGUSER"], "password": environment["PGPASSWORD"], "connect_timeout": 10}
    for key in ("sslmode", "sslrootcert", "sslcert", "sslkey", "channel_binding"):
        if "PG" + key.upper() in environment:
            kwargs[key] = environment["PG" + key.upper()]
    return psycopg.connect(**kwargs)


def backup(environment: dict[str, str], destination: str | None) -> None:
    if destination:
        path = Path(destination)
    else:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        path = Path("/mnt/workspace/zaozhanggui/backups") / f"zaozhanggui-{stamp}.dump"
    if not path.is_absolute():
        raise ValueError("备份输出必须为绝对路径")
    data = Path(os.environ.get("PGDATA", "/mnt/workspace/zaozhanggui/postgresql/15/data")).resolve()
    path = path.resolve()
    if path == data or data in path.parents:
        raise ValueError("备份不能写入 PGDATA")
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    os.close(descriptor)
    try:
        subprocess.run([f"{PG_BIN}/pg_dump", "--format=custom", "--no-owner", "--no-privileges", "--file", str(path)],
                       env=environment, check=True, timeout=600)
    except Exception:
        path.unlink(missing_ok=True)
        raise
    print(f"备份已写入：{path}")


def restore(environment: dict[str, str], archive: str | None, confirm: bool) -> None:
    if not confirm or not archive:
        raise ValueError("恢复需要指定归档绝对路径及 --confirm-empty-target，仅允许空的应用库")
    path = Path(archive)
    if not path.is_absolute() or not path.is_file():
        raise ValueError("恢复归档不存在或不是绝对路径")
    supervisor = ["/usr/bin/supervisorctl", "-c", "/app/deploy/modelscope/supervisord.conf"]
    status = subprocess.run(supervisor + ["status", "api", "worker", "media-worker"], capture_output=True, text=True)
    if status.returncode not in {0, 3} or "RUNNING" in status.stdout or "STARTING" in status.stdout:
        raise ValueError("恢复前必须显式停止 API、Worker 与媒体 Worker，并确认 supervisor 可用")
    with connect(environment) as connection:
        count = connection.execute("SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
                                   "WHERE n.nspname='public' AND c.relkind IN ('r','p','v','m','f','S')").fetchone()[0]
        if count:
            raise ValueError("目标 public schema 非空，拒绝覆盖；请在维护窗口准备独立空目标库")
    subprocess.run([f"{PG_BIN}/pg_restore", "--list", str(path)], env=environment,
                   check=True, stdout=subprocess.DEVNULL, timeout=30)
    subprocess.run([f"{PG_BIN}/pg_restore", "--no-owner", "--no-privileges", "--exit-on-error", "--single-transaction",
                    "--dbname", environment["PGDATABASE"], str(path)], env=environment, check=True, timeout=600)
    print("恢复完成；请校验迁移版本、关键数据和权限后重启容器")


def main() -> None:
    parser = argparse.ArgumentParser(description="灶掌柜 PostgreSQL 管理员备份/恢复")
    parser.add_argument("action", choices=("backup", "restore"))
    parser.add_argument("path", nargs="?")
    parser.add_argument("--confirm-empty-target", action="store_true")
    args = parser.parse_args()
    environment = database_environment()
    if args.action == "backup":
        backup(environment, args.path)
    else:
        restore(environment, args.path, args.confirm_empty_target)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        if isinstance(exc, ValueError):
            print(str(exc), file=sys.stderr)
        else:
            print(f"备份/恢复失败（{type(exc).__name__}），请检查目标库、连接与归档", file=sys.stderr)
        sys.exit(1)
