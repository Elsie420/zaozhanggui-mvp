from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
import json
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import select

from ..models import AuditLog, IdempotencyKey, PlatformConnection, SourceScope


def now():
    return datetime.now(timezone.utc)


def canonical(value) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)


def content_hash(value) -> str:
    return sha256(canonical(value).encode()).hexdigest()


def fail(code: str, message: str, status=409):
    raise HTTPException(status_code=status, detail={"code": code, "message": message})


@dataclass(frozen=True)
class Actor:
    user_id: UUID
    tenant_id: UUID | None
    store_id: UUID | None
    membership_id: UUID | None
    display_name: str


def scoped(model, actor: Actor):
    return select(model).where(model.tenant_id == actor.tenant_id, model.store_id == actor.store_id)


def scope_values(actor, source_id=None):
    values = {"tenant_id": actor.tenant_id, "store_id": actor.store_id}
    if source_id is not None:
        values["source_scope_id"] = source_id
    return values


def connection_for(session, actor, *, lock=False, platform="DOUYIN_LIFE"):
    from ..platforms.registry import PLATFORMS
    if platform not in PLATFORMS:
        fail("PLATFORM_UNSUPPORTED", "不支持的平台", 422)
    query = scoped(PlatformConnection, actor).where(PlatformConnection.platform == platform)
    connection = session.scalar(query.with_for_update() if lock else query)
    if connection is None:
        fail("CONNECTION_NOT_FOUND", "请先初始化本店连接", 404)
    return connection


def source_for(session, actor, *, lock=False, platform="DOUYIN_LIFE"):
    connection = connection_for(session, actor, lock=lock, platform=platform)
    source = session.get(SourceScope, connection.active_source_scope_id) if connection.active_source_scope_id else None
    if source is None:
        fail("SOURCE_REQUIRED", "请先使用演示店或完成真实连接")
    return connection, source


def active_source_ids(session, actor, *, platform="ALL", mode=None):
    from ..platforms.registry import PLATFORMS
    if platform != "ALL" and platform not in PLATFORMS:
        fail("PLATFORM_UNSUPPORTED", "不支持的平台", 422)
    if mode is not None and mode not in {"MOCK", "LIVE"}:
        fail("MODE_INVALID", "请选择演示或真实数据", 422)
    query = scoped(SourceScope, actor).join(PlatformConnection,
        PlatformConnection.active_source_scope_id == SourceScope.id)
    if platform != "ALL":
        query = query.where(SourceScope.platform == platform)
    if mode is not None:
        condition = SourceScope.provider_environment == "LOCAL_MOCK"
        query = query.where(condition if mode == "MOCK" else ~condition)
    return list(session.scalars(query.with_only_columns(SourceScope.id)))


def audit(session, actor, action, target_type, target_id, source_id=None, details=None):
    actor_type = "ADMIN" if actor.tenant_id is None else "OWNER"
    session.add(AuditLog(**scope_values(actor, source_id), actor_type=actor_type, actor_user_id=actor.user_id,
                         action=action, target_type=target_type, target_id=str(target_id), request_id=uuid4(),
                         details=details or {}))


def idempotent(session, actor, key: str | None, route: str, payload: dict, operation):
    """Caller locks the store row first, serializing same-store idempotent mutations."""
    from datetime import timedelta
    from ..models import Store
    session.scalar(select(Store).where(Store.id == actor.store_id, Store.tenant_id == actor.tenant_id).with_for_update())
    if not key or not 8 <= len(key) <= 200:
        fail("IDEMPOTENCY_KEY_REQUIRED", "请为该操作提供幂等标识", 400)
    key_hash, request_hash = content_hash(key), content_hash(payload)
    old = session.scalar(scoped(IdempotencyKey, actor).where(
        IdempotencyKey.subject_key == str(actor.user_id), IdempotencyKey.route_key == route,
        IdempotencyKey.key_hash == key_hash))
    if old and old.expires_at > now():
        if old.request_hash != request_hash:
            fail("IDEMPOTENCY_CONFLICT", "相同操作标识不能用于不同内容")
        return old.response_snapshot
    if old:
        session.delete(old)
        session.flush()
    result, resource_type, resource_id, status = operation()
    session.add(IdempotencyKey(**scope_values(actor), subject_key=str(actor.user_id), route_key=route,
                              key_hash=key_hash, request_hash=request_hash, state="COMPLETED",
                              resource_type=resource_type, resource_id=resource_id, response_status=status,
                              response_snapshot=result, expires_at=now() + timedelta(days=7)))
    return result
