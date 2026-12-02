"""Media intent keys never expire: an old browser tab must never bill again."""
from sqlalchemy import select

from ..models import IdempotencyKey, Store
from ..services.common import content_hash, fail, idempotent, scoped


def media_idempotent(session, actor, key, route, payload, operation):
    session.scalar(select(Store).where(Store.id == actor.store_id, Store.tenant_id == actor.tenant_id).with_for_update())
    if not key or not 8 <= len(key) <= 200:
        fail("IDEMPOTENCY_KEY_REQUIRED", "请为该操作提供幂等标识", 400)
    previous = session.scalar(scoped(IdempotencyKey, actor).where(IdempotencyKey.subject_key == str(actor.user_id),
                              IdempotencyKey.route_key == route, IdempotencyKey.key_hash == content_hash(key)))
    if previous:
        if previous.request_hash != content_hash(payload):
            fail("IDEMPOTENCY_CONFLICT", "相同操作标识不能用于不同内容")
        return previous.response_snapshot
    return idempotent(session, actor, key, route, payload, operation)
