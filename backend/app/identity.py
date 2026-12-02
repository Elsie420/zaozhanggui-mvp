from dataclasses import dataclass
from datetime import timedelta
import hmac
import secrets
import threading
import time

from fastapi import Request
from sqlalchemy import select

from .models import AuthSession, Membership, Store, Tenant, User
from .security import csrf_for, digest, hash_password, valid_origin, verify_password
from .services.common import Actor, audit, fail, now

COOKIE_NAME = "zzg_session"
_attempts: dict[str, list[float]] = {}
_attempts_lock = threading.Lock()


def check_origin(request: Request):
    if not valid_origin(request.headers.get("origin"), request.app.state.settings.app_public_origin):
        fail("ORIGIN_REJECTED", "请求来源与应用入口不一致，请刷新页面", 403)


def session_token(request: Request):
    # ModelScope's proxy reserves Authorization; Safari may reject iframe cookies.
    custom = request.headers.get("x-zzg-ctx", "").strip()
    if custom:
        return custom, "header"
    header = request.headers.get("authorization", "")
    if header[:7].lower() == "bearer ":
        value = header[7:].strip()
        if value:
            return value, "bearer"
    cookie = request.cookies.get(COOKIE_NAME)
    return (cookie, "cookie") if cookie else (None, "none")


def authenticate(request: Request, session, *, write=False, mode="OWNER"):
    settings = request.app.state.settings
    token, via = session_token(request)
    row = session.scalar(select(AuthSession).where(AuthSession.token_hash == digest(token))) if token else None
    if row is None or row.revoked_at or row.expires_at <= now():
        fail("LOGIN_REQUIRED", "请先登录", 401)
    user = session.get(User, row.user_id)
    if not user or user.status != "ACTIVE":
        fail("ACCESS_REVOKED", "账号或门店访问权限已停用", 403)
    if row.privilege_mode == "OWNER":
        membership = session.get(Membership, row.membership_id)
        store = session.get(Store, row.store_id)
        tenant = session.get(Tenant, row.tenant_id)
        if (user.system_role != "NONE" or not membership or membership.status != "ACTIVE"
                or membership.role != "OWNER" or membership.user_id != user.id
                or membership.store_id != row.store_id or membership.tenant_id != row.tenant_id
                or not store or store.status != "ACTIVE" or not tenant or tenant.status != "ACTIVE"):
            fail("ACCESS_REVOKED", "账号或门店访问权限已停用", 403)
        actor = Actor(user.id, row.tenant_id, row.store_id, membership.id, user.display_name)
        role = "OWNER"
        store_data = {"id": str(store.id), "name": store.name}
    elif (row.privilege_mode == "ADMIN" and user.system_role == "ADMIN"
          and row.tenant_id is None and row.store_id is None and row.membership_id is None):
        actor = Actor(user.id, None, None, None, user.display_name)
        role = "ADMIN"
        store_data = None
    else:
        fail("ACCESS_REVOKED", "账号访问权限已停用", 403)
    if mode not in {"ANY", row.privilege_mode}:
        fail("ACCESS_REVOKED", "当前账号没有访问此功能的权限", 403)
    if write:
        check_origin(request)
        if via == "cookie":
            csrf = request.headers.get("x-csrf-token", "")
            if not hmac.compare_digest(row.csrf_hash, digest(csrf)):
                fail("CSRF_REJECTED", "页面会话已更新，请刷新重试", 403)
    return actor, {"user": {"display_name": user.display_name}, "role": role,
                   "csrf_token": csrf_for(token, settings.session_secret.get_secret_value()),
                   "store": store_data, "demo_only": settings.demo_only}


def login(request, session, login_name, password, response):
    check_origin(request)
    settings = request.app.state.settings
    key = digest((request.client.host if request.client else "unknown") + ":" + login_name.lower())
    with _attempts_lock:
        clock = time.monotonic()
        if len(_attempts) > 10000:
            _attempts.clear()
        recent = [t for t in _attempts.get(key, []) if clock - t < 300]
        if len(recent) >= 10:
            fail("LOGIN_RATE_LIMIT", "尝试过于频繁，请五分钟后再试", 429)
        _attempts[key] = recent + [clock]
    user = session.scalar(select(User).where(User.login_name == login_name.strip().lower(), User.status == "ACTIVE"))
    encoded = user.password_hash if user else hash_password("timing-equalizer")
    if not verify_password(password, encoded) or not user:
        fail("LOGIN_FAILED", "账号或密码不正确", 401)
    if user.system_role == "ADMIN":
        if session.scalar(select(Membership.id).where(Membership.user_id == user.id).limit(1)) is not None:
            fail("ACCESS_REVOKED", "管理员账号不能关联门店权限", 403)
        privilege_mode = "ADMIN"
        actor = Actor(user.id, None, None, None, user.display_name)
        store_data = None
    elif user.system_role == "NONE":
        member = session.scalar(select(Membership).where(Membership.user_id == user.id, Membership.status == "ACTIVE", Membership.role == "OWNER"))
        if not member:
            fail("ACCESS_REVOKED", "当前账号没有老板业务权限", 403)
        store, tenant = session.get(Store, member.store_id), session.get(Tenant, member.tenant_id)
        if store.status != "ACTIVE" or tenant.status != "ACTIVE":
            fail("ACCESS_REVOKED", "门店已停用", 403)
        privilege_mode = "OWNER"
        actor = Actor(user.id, member.tenant_id, member.store_id, member.id, user.display_name)
        store_data = {"id": str(store.id), "name": store.name}
    else:
        fail("ACCESS_REVOKED", "当前账号没有登录权限", 403)
    token = secrets.token_urlsafe(48)
    csrf = csrf_for(token, settings.session_secret.get_secret_value())
    session.add(AuthSession(user_id=user.id, privilege_mode=privilege_mode,
                            tenant_id=actor.tenant_id, store_id=actor.store_id, membership_id=actor.membership_id,
                            token_hash=digest(token), csrf_hash=digest(csrf),
                            expires_at=now()+timedelta(hours=12)))
    embedded = settings.app_env == "production"
    response.set_cookie(COOKIE_NAME, token, httponly=True, secure=embedded,
                        samesite="none" if embedded else "lax", max_age=43200, path="/")
    with _attempts_lock:
        _attempts.pop(key, None)
    audit(session, actor, "LOGIN", "user", user.id)
    return {"user": {"display_name": user.display_name}, "role": privilege_mode,
            "csrf_token": csrf, "store": store_data, "demo_only": settings.demo_only, "token": token}
