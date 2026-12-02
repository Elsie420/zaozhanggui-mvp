from datetime import timedelta
from uuid import UUID

from fastapi import APIRouter, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, func

from ..identity import authenticate
from ..models import ChatAction, ChatConversation, ChatMessage, ModelConfigVersion
from ..services.common import content_hash, fail, now
from .provider import ProviderError, decrypt_key, encrypt_key, validate_base_url, verify_provider
from .service import (create_conversation, conversations, detail, get_conversation,
                      message_json, model_config_json, send_message)

router = APIRouter()


class ConversationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str | None = Field(default=None, max_length=160)


class SendMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=4000)
    platform: str
    mode: str


class ModelConfigInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    base_url: str = Field(min_length=1, max_length=500)
    model: str = Field(min_length=1, max_length=160)
    api_key: str | None = Field(default=None, max_length=4000)
    clear_api_key: bool = False
    enabled: bool = False
    thinking_mode: str = "non_reasoning"
    expected_version: int | None = Field(default=None, ge=0)


def _active_config(session):
    return session.scalar(select(ModelConfigVersion).order_by(ModelConfigVersion.version.desc()).limit(1))


@router.get("/api/v1/chat/conversations")
def list_conversations(request: Request):
    with request.app.state.session_factory() as session:
        actor, _ = authenticate(request, session)
        return conversations(session, actor)


@router.post("/api/v1/chat/conversations")
def new_conversation(payload: ConversationCreate, request: Request):
    with request.app.state.session_factory.begin() as session:
        actor, _ = authenticate(request, session, write=True)
        return create_conversation(session, actor, payload.title)


@router.get("/api/v1/chat/conversations/{conversation_id}")
def conversation_detail(conversation_id: UUID, request: Request):
    with request.app.state.session_factory() as session:
        actor, _ = authenticate(request, session)
        return detail(session, actor, conversation_id)


@router.post("/api/v1/chat/conversations/{conversation_id}/messages", status_code=status.HTTP_202_ACCEPTED)
def post_message(conversation_id: UUID, payload: SendMessage, request: Request):
    with request.app.state.session_factory.begin() as session:
        actor, _ = authenticate(request, session, write=True)
        return send_message(session, actor, conversation_id, request.headers.get("idempotency-key"), payload.model_dump())


@router.post("/api/v1/chat/actions/{action_id}/confirm")
def confirm_action(action_id: UUID, request: Request):
    with request.app.state.session_factory.begin() as session:
        actor, _ = authenticate(request, session, write=True)
        action = session.scalar(select(ChatAction).where(ChatAction.id == action_id,
            ChatAction.tenant_id == actor.tenant_id, ChatAction.store_id == actor.store_id,
            ChatAction.owner_user_id == actor.user_id).with_for_update())
        if not action:
            fail("ACTION_NOT_FOUND", "该操作不存在或不属于当前门店", 404)
        if action.consumed_at:
            return {"status": "already_confirmed"}
        if action.expires_at <= now():
            fail("ACTION_EXPIRED", "操作卡已过期，请重新生成预览")
        from ..models import SourceScope
        source = session.get(SourceScope, action.source_scope_id)
        from ..services.common import active_source_ids
        if action.source_scope_id not in active_source_ids(session, actor, platform=source.platform):
            fail("SOURCE_CHANGED", "当前数据源已变化，请重新检查并确认")
        if action.action_type == "save_package_input":
            from ..models import PlatformProduct
            from ..services.packages import latest_input, product_for, save_input
            product = product_for(session, actor, action.object_id, lock=True)
            if product.source_scope_id != action.source_scope_id:
                fail("SOURCE_CHANGED", "商品数据源已变化，请重新检查预览")
            old = latest_input(session, product)
            if (old.input_version if old else 0) + 1 != action.object_version:
                fail("OBJECT_VERSION_CHANGED", "套餐资料已经更新，请重新预览")
            result = save_input(session, actor, product, action.payload["input"])
            action.consumed_at = now()
            return {"status": "confirmed", "action_id": str(action.id), "result": result}
        if action.action_type == "edit_draft":
            from ..services.packages import draft_for, edit
            draft = draft_for(session, actor, action.object_id, lock=True)
            if draft.source_scope_id != action.source_scope_id or draft.current_version != action.object_version:
                fail("OBJECT_VERSION_CHANGED", "草稿已经更新，请重新预览")
            result = edit(session, actor, draft, action.payload)
            action.consumed_at = now()
            return {"status": "confirmed", "action_id": str(action.id), "result": result}
        if action.action_type == "confirm_draft":
            from ..services.packages import confirm, draft_for
            draft = draft_for(session, actor, action.object_id, lock=True)
            if draft.source_scope_id != action.source_scope_id or draft.current_version != action.object_version:
                fail("OBJECT_VERSION_CHANGED", "草稿已经更新，请重新预览")
            result = confirm(session, actor, draft, action.payload)
            action.consumed_at = now()
            return {"status": "confirmed", "action_id": str(action.id), "result": result}
        if action.action_type == "export_draft":
            from ..services.packages import draft_for, export
            draft = draft_for(session, actor, action.object_id, lock=True)
            if draft.source_scope_id != action.source_scope_id or draft.current_version != action.object_version:
                fail("OBJECT_VERSION_CHANGED", "草稿已经更新，请重新预览")
            result = export(session, actor, draft, action.payload)
            action.consumed_at = now()
            return {"status": "confirmed", "action_id": str(action.id), "result": result}
        fail("ACTION_UNSUPPORTED", "此操作类型尚未开放，未执行任何业务变更", 422)


@router.get("/api/v1/chat/status")
def chat_status(request: Request):
    with request.app.state.session_factory() as session:
        authenticate(request, session)
        row = _active_config(session)
        ready = bool(row and row.enabled and row.api_key_ciphertext and row.capabilities.get("verified"))
        return {"model_available": ready, "reason": None if ready else "未配置或未验证模型，使用规则模式"}


@router.get("/api/v1/admin/model-config")
def get_model_config(request: Request):
    with request.app.state.session_factory() as session:
        authenticate(request, session, mode="ADMIN")
        return model_config_json(_active_config(session))


@router.put("/api/v1/admin/model-config")
def put_model_config(payload: ModelConfigInput, request: Request):
    with request.app.state.session_factory.begin() as session:
        actor, _ = authenticate(request, session, write=True, mode="ADMIN")
        if payload.thinking_mode not in {"non_reasoning", "enable_thinking_false", "reasoning_effort_none"}:
            fail("THINKING_MODE_INVALID", "不支持的思考控制方式", 422)
        if not validate_base_url(payload.base_url):
            fail("MODEL_URL_UNSAFE", "模型地址必须为可公网访问的 HTTPS 地址", 422)
        current = _active_config(session)
        if payload.expected_version is not None and (current.version if current else 0) != payload.expected_version:
            fail("MODEL_CONFIG_CONFLICT", "模型配置已更新，请刷新后重试")
        key = current.api_key_ciphertext if current else None
        if payload.clear_api_key:
            key = None
        elif payload.api_key and payload.api_key.strip():
            try:
                key = encrypt_key(request.app.state.settings, payload.api_key.strip())
            except ProviderError as exc:
                fail("MODEL_CONFIG_ENCRYPTION_REQUIRED", str(exc), 409)
        caps = {"connection": False, "tools": False, "thinking_off": False, "verified": False}
        if current:
            caps = current.capabilities or caps
        if (payload.base_url != (current.base_url if current else None) or payload.model != (current.model if current else None)
                or payload.thinking_mode != (current.thinking_mode if current else None) or key != (current.api_key_ciphertext if current else None)):
            caps = {"connection": False, "tools": False, "thinking_off": False, "verified": False}
        version = (current.version if current else 0) + 1
        row = ModelConfigVersion(version=version, base_url=payload.base_url.rstrip("/"), model=payload.model.strip(),
            api_key_ciphertext=key, enabled=payload.enabled and bool(key and caps.get("verified")),
            thinking_mode=payload.thinking_mode, capabilities=caps,
            diagnostic=None if caps.get("verified") else "请先测试连接、工具调用与思考控制能力",
            created_by=actor.user_id)
        session.add(row)
        session.flush()
        return model_config_json(row)


@router.post("/api/v1/admin/model-config/test")
def test_model_config(payload: dict, request: Request):
    with request.app.state.session_factory.begin() as session:
        authenticate(request, session, write=True, mode="ADMIN")
        row = _active_config(session)
        if not row or payload.get("version") != row.version:
            fail("MODEL_CONFIG_CONFLICT", "模型配置版本已变化，请刷新")
        if not row.api_key_ciphertext:
            row.capabilities = {"connection": False, "tools": False, "thinking_off": False, "verified": False}
            row.enabled = False
            row.diagnostic = "缺少 API Key，未执行供应商连接和工具调用测试"
            return model_config_json(row)
        try:
            caps, _ = verify_provider({"base_url": row.base_url, "model": row.model,
                                       "thinking_mode": row.thinking_mode},
                                      decrypt_key(request.app.state.settings, row.api_key_ciphertext))
            row.capabilities = caps
            row.enabled = bool(caps.get("verified"))
            row.diagnostic = None if row.enabled else "连接和工具调用成功，但思考关闭能力未验证"
        except ProviderError as exc:
            row.capabilities = {"connection": False, "tools": False, "thinking_off": False, "verified": False}
            row.enabled = False
            row.diagnostic = str(exc)[:1000]
        return model_config_json(row)
