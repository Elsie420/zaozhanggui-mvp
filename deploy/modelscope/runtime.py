"""Validate runtime configuration without printing or shell-expanding credentials."""
from __future__ import annotations

import os
import pwd
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

from sqlalchemy.engine import URL


PG_BIN = "/usr/lib/postgresql/15/bin"
PG_SOCKET = Path("/run/zaozhanggui-pg")
DEFAULT_PGDATA = "/var/lib/postgresql/15/data"
WORKSPACE_MOUNT = "/mnt/workspace"


def require(name: str) -> str:
    value = os.environ.get(name, "")
    if not value or value.isspace() or "\x00" in value:
        raise ValueError(f"请配置运行时变量 {name}")
    return value


def resolve_pgdata() -> Path:
    """Object-storage mounts do not retain the permissions required by PostgreSQL."""
    configured = os.environ.get("PGDATA", "").strip() or DEFAULT_PGDATA
    candidate = Path(configured)
    if not candidate.is_absolute() or any(part.is_symlink() for part in (candidate, *candidate.parents)):
        raise ValueError("PGDATA 必须为独立的绝对目录，不能是符号链接")
    if candidate.is_relative_to(WORKSPACE_MOUNT):
        print(f"[startup] {WORKSPACE_MOUNT} 为持久挂载卷，chmod/chown 不落盘，PostgreSQL 无法在其中初始化；"
              f"已改用容器本地目录 {DEFAULT_PGDATA}；容器重建后数据库不会保留，请使用外部数据库或备份恢复", flush=True)
        candidate = Path(DEFAULT_PGDATA)
    return candidate


def prepare() -> None:
    if len(require("SESSION_SECRET")) < 32:
        raise ValueError("SESSION_SECRET 至少需要 32 个字符")
    origin = require("APP_PUBLIC_ORIGIN")
    parsed = urlsplit(origin)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc or parsed.path not in {"", "/"} or parsed.query or parsed.fragment:
        raise ValueError("APP_PUBLIC_ORIGIN 必须是应用的完整源地址，不含路径、查询或片段")
    if os.environ.get("APP_ENV", "production").lower() == "production" and parsed.scheme != "https":
        raise ValueError("生产环境 APP_PUBLIC_ORIGIN 必须使用 HTTPS；本地 HTTP 调试使用 APP_ENV=development")
    require("BOOTSTRAP_ADMIN_LOGIN").strip()
    require("BOOTSTRAP_ADMIN_PASSWORD")
    mode = os.environ.get("DATABASE_MODE", "embedded").lower()
    if mode not in {"embedded", "external"}:
        raise ValueError("DATABASE_MODE 只能为 embedded 或 external")
    os.environ["DATABASE_MODE"] = mode
    os.environ["APP_ENV"] = os.environ.get("APP_ENV", "production")
    os.environ["EMBEDDED_PG"] = "true" if mode == "embedded" else "false"
    if mode == "external":
        require("DATABASE_URL")
        # Do not stat, create, chown or initialize PGDATA in external mode.
        return
    if os.environ.get("DATABASE_URL", "").strip():
        raise ValueError("embedded 模式请移除 DATABASE_URL，连接串由 POSTGRES_* 生成，避免双重配置冲突")
    db_name, db_user, db_password = (require(key) for key in ("POSTGRES_DB", "POSTGRES_USER", "POSTGRES_PASSWORD"))
    for key, value in (("POSTGRES_DB", db_name), ("POSTGRES_USER", db_user)):
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,62}", value) or value.startswith("pg_") or value in {"postgres", "template0", "template1"}:
            raise ValueError(f"{key} 请使用小写字母开头的应用专用名称（字母、数字、下划线，最长 63 位）")
    if len(db_password) < 16:
        raise ValueError("POSTGRES_PASSWORD 至少需要 16 个字符")
    data = resolve_pgdata()
    pg_user = pwd.getpwnam("postgres")
    data.mkdir(parents=True, exist_ok=True)
    existing = list(data.iterdir())
    if existing:
        version_file = data / "PG_VERSION"
        if not version_file.is_file() or version_file.read_text(encoding="ascii").strip() != "15":
            raise ValueError("PGDATA 非空且不是 PostgreSQL 15 数据目录；已停止，不会清空或重建")
        if data.stat().st_uid != pg_user.pw_uid:
            raise ValueError("已有 PGDATA 所有者不是 postgres；请管理员检查卷权限，不自动递归改写数据")
    else:
        if not os.environ.get("BOOTSTRAP_OWNER_LOGIN", "").strip() or not os.environ.get("BOOTSTRAP_OWNER_PASSWORD", "").strip():
            raise ValueError("首次空库必须配置 BOOTSTRAP_OWNER_LOGIN 与 BOOTSTRAP_OWNER_PASSWORD")
        os.chown(data, pg_user.pw_uid, pg_user.pw_gid)
    os.chmod(data, 0o700)
    PG_SOCKET.mkdir(parents=True, exist_ok=True)
    os.chown(PG_SOCKET, pg_user.pw_uid, pg_user.pw_gid)
    os.chmod(PG_SOCKET, 0o700)
    os.environ["PGDATA"] = str(data)
    if not existing:
        print("[startup] 初始化空的 PostgreSQL 15 数据目录", flush=True)
        subprocess.run(["runuser", "-u", "postgres", "--", f"{PG_BIN}/initdb", "-D", str(data),
                        "--encoding=UTF8", "--locale=C.UTF-8", "--auth-local=peer", "--auth-host=scram-sha-256"], check=True)
        os.environ["PG_CLUSTER_CREATED"] = "true"
    else:
        os.environ["PG_CLUSTER_CREATED"] = "false"
        print("[startup] 复用已有 PostgreSQL 15 数据目录", flush=True)
    os.environ["DATABASE_URL"] = URL.create("postgresql+psycopg", username=db_user, password=db_password,
                                           host="127.0.0.1", port=5432, database=db_name).render_as_string(hide_password=False)


if __name__ == "__main__":
    try:
        prepare()
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        print(f"[startup] 配置或数据目录检查失败：{exc}", file=sys.stderr, flush=True)
        sys.exit(78)
    os.execv("/usr/bin/supervisord", ["supervisord", "-n", "-c", "/app/deploy/modelscope/supervisord.conf"])
