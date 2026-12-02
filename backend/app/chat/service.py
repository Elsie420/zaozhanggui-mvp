from datetime import timedelta
from hashlib import sha256
import json
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import func, select

from ..identity import authenticate
from ..models import ChatAction, ChatConversation, ChatMessage, ChatSendKey, ModelConfigVersion, SourceScope, PlatformConnection, Store, TaskRow
from ..runtime.queue import enqueue, task_json
from ..services.common import active_source_ids, content_hash, fail, now


def _conversation_json(row):
    return {"id": str(row.id), "title": row.title, "created_at": row.created_at.isoformat(), "updated_at": row.updated_at.isoformat()}


def message_json(row):
    return {"id": str(row.id), "role": row.role, "text": row.text, "status": row.status,
            "execution_mode": row.execution_mode, "fallback_reason": row.fallback_reason,
            "platform": row.platform, "mode": row.mode, "task_id": str(row.task_id) if row.task_id else None,
            "cards": row.cards or [], "created_at": row.created_at.isoformat()}


def conversations(session, actor):
    return [_conversation_json(row) for row in session.scalars(select(ChatConversation).where(
        ChatConversation.tenant_id == actor.tenant_id, ChatConversation.store_id == actor.store_id,
        ChatConversation.owner_user_id == actor.user_id).order_by(ChatConversation.updated_at.desc()).limit(100))]


def get_conversation(session, actor, conversation_id, *, lock=False):
    q = select(ChatConversation).where(ChatConversation.id == conversation_id,
        ChatConversation.tenant_id == actor.tenant_id, ChatConversation.store_id == actor.store_id,
        ChatConversation.owner_user_id == actor.user_id)
    row = session.scalar(q.with_for_update() if lock else q)
    if not row:
        fail("CONVERSATION_NOT_FOUND", "没有该对话", 404)
    return row


def detail(session, actor, conversation_id):
    row = get_conversation(session, actor, conversation_id)
    messages = session.scalars(select(ChatMessage).where(ChatMessage.conversation_id == row.id).order_by(ChatMessage.sequence))
    return {**_conversation_json(row), "messages": [message_json(m) for m in messages]}


def create_conversation(session, actor, title=None):
    store = session.scalar(select(Store).where(Store.id == actor.store_id, Store.tenant_id == actor.tenant_id).with_for_update())
    row = ChatConversation(tenant_id=actor.tenant_id, store_id=actor.store_id, owner_user_id=actor.user_id,
                           title=(title or "新对话").strip()[:160] or "新对话")
    session.add(row)
    session.flush()
    return _conversation_json(row)


def active_source(session, actor, platform, mode):
    ids = active_source_ids(session, actor, platform=platform,
                            mode=mode or ("MOCK" if platform == "ALL" else None))
    if not ids:
        fail("SOURCE_REQUIRED", "当前平台和数据模式没有可用数据源")
    source = session.get(SourceScope, ids[0])
    connection = session.get(PlatformConnection, source.connection_id)
    return source, connection


def send_message(session, actor, conversation_id, key, payload):
    row = get_conversation(session, actor, conversation_id, lock=True)
    session.scalar(select(Store).where(Store.id == actor.store_id, Store.tenant_id == actor.tenant_id).with_for_update())
    if not key or not 8 <= len(key) <= 200:
        fail("IDEMPOTENCY_KEY_REQUIRED", "请为该消息提供幂等标识", 400)
    if not payload["text"].strip() or len(payload["text"]) > 4000:
        fail("MESSAGE_INVALID", "消息不能为空且不能超过4000字", 422)
    if payload["platform"] not in {"ALL", "DOUYIN_LIFE", "DOUYIN_TAKEOUT", "TAOBAO_SHANGOU_INSTORE", "MEITUAN_WAIMAI"}:
        fail("PLATFORM_UNSUPPORTED", "不支持的平台", 422)
    if payload["mode"] not in {"MOCK", "LIVE"}:
        fail("MODE_INVALID", "请选择演示或真实数据", 422)
    request_hash = content_hash(payload)
    key_hash = sha256(key.encode()).hexdigest()
    old = session.scalar(select(ChatSendKey).where(ChatSendKey.conversation_id == row.id,
        ChatSendKey.owner_user_id == actor.user_id, ChatSendKey.key_hash == key_hash))
    if old:
        if old.request_hash != request_hash:
            fail("IDEMPOTENCY_CONFLICT", "相同消息标识不能用于不同内容")
        assistant = session.get(ChatMessage, old.assistant_message_id)
        task = session.get(TaskRow, assistant.task_id) if assistant and assistant.task_id else None
        if task is None:
            fail("IDEMPOTENCY_STATE_INVALID", "该消息的任务记录不可用，请刷新对话后重试", 409)
        return task_json(task)
    if session.scalar(select(ChatMessage.id).where(ChatMessage.conversation_id == row.id,
        ChatMessage.role == "assistant", ChatMessage.status.in_(["queued", "running", "waiting"])).limit(1)):
        fail("CONVERSATION_BUSY", "请等待当前对话任务完成", 409)
    source, connection = active_source(session, actor, payload["platform"], payload["mode"])
    source_ids = active_source_ids(session, actor, platform=payload["platform"], mode=payload["mode"])
    config = session.scalar(select(ModelConfigVersion).order_by(ModelConfigVersion.version.desc()).limit(1))
    config_snapshot = {"version": config.version, "base_url": config.base_url, "model": config.model,
                       "api_key_ciphertext": config.api_key_ciphertext, "thinking_mode": config.thinking_mode,
                       "enabled": config.enabled, "capabilities": config.capabilities} if config else {}
    last_seq = session.scalar(select(func.max(ChatMessage.sequence)).where(ChatMessage.conversation_id == row.id)) or 0
    user = ChatMessage(conversation_id=row.id, tenant_id=actor.tenant_id, store_id=actor.store_id,
        sequence=last_seq + 1, role="user", text=payload["text"].strip(), status="succeeded",
        platform=payload["platform"], mode=payload["mode"], source_scope_id=source.id, request_hash=request_hash)
    assistant = ChatMessage(conversation_id=row.id, tenant_id=actor.tenant_id, store_id=actor.store_id,
        sequence=last_seq + 2, role="assistant", text="正在处理…", status="queued", platform=payload["platform"],
        mode=payload["mode"], source_scope_id=source.id, model_config_snapshot=config_snapshot)
    session.add_all([user, assistant])
    session.flush()
    task = enqueue(session, actor, connection, source, "agent_turn", {"conversation_id": str(row.id),
        "user_message_id": str(user.id), "assistant_message_id": str(assistant.id), "text": user.text,
        "platform": user.platform, "mode": user.mode, "source_scope_id": str(source.id),
        "source_scope_ids": [str(source_id) for source_id in source_ids],
        "model_config": config_snapshot}, trigger="agent")
    assistant.task_id = task.id
    session.add(ChatSendKey(conversation_id=row.id, owner_user_id=actor.user_id, key_hash=key_hash,
        request_hash=request_hash, user_message_id=user.id, assistant_message_id=assistant.id))
    if row.title == "新对话":
        row.title = user.text[:40]
    row.updated_at = now()
    return task_json(task)


def model_config_json(row):
    if not row:
        return {"version": 0, "base_url": "", "model": "", "enabled": False, "has_api_key": False,
                "thinking_mode": "non_reasoning", "capabilities": {"connection": False, "tools": False, "thinking_off": False, "verified": False}}
    return {"version": row.version, "base_url": row.base_url, "model": row.model, "enabled": row.enabled,
            "has_api_key": bool(row.api_key_ciphertext), "thinking_mode": row.thinking_mode,
            "capabilities": row.capabilities or {}, "diagnostic": row.diagnostic}
