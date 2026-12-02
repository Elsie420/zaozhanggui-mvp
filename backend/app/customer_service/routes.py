from uuid import UUID

from fastapi import APIRouter, Request, Response

from ..identity import authenticate
from ..merchant_ai.service import resolve_model
from ..services.common import fail, scoped
from . import service
from .models import CustomerConversation
from .schemas import ConversationInput, GenerateInput, MockMessageInput, ReplyInput, SettingsInput


router = APIRouter(prefix="/api/v1/customer-service", tags=["customer-service"])


@router.get("/platforms")
def platforms(request: Request):
    with request.app.state.session_factory() as session:
        authenticate(request, session)
    return [{"id": key, "name": name, "mode": "mock", "live_ready": False,
             "message": "模拟接入；官方授权、消息订阅、验签和发送联调待完成"} for key, name in service.PLATFORMS.items()]


@router.get("/model/status")
def model_status(request: Request):
    with request.app.state.session_factory() as session:
        actor, _ = authenticate(request, session)
        try:
            endpoint = resolve_model(session, request.app.state.settings, actor.tenant_id, actor.store_id, "customer_service")
            return {"configured": bool(endpoint), "model": endpoint.model if endpoint else None, "delivery": "mock_only"}
        except RuntimeError:
            return {"configured": False, "model": None, "message": "本店客服模型配置暂不可用，请检查模型设置。", "delivery": "mock_only"}


@router.get("/settings")
def get_settings(request: Request):
    with request.app.state.session_factory() as session:
        actor, _ = authenticate(request, session)
        return service.settings_json(session, actor)


@router.put("/settings")
def put_settings(payload: SettingsInput, request: Request):
    with request.app.state.session_factory.begin() as session:
        actor, _ = authenticate(request, session, write=True)
        return service.save_settings(session, actor, payload.model_dump())


@router.get("/conversations")
def conversations(request: Request):
    with request.app.state.session_factory() as session:
        actor, _ = authenticate(request, session)
        rows = session.scalars(scoped(CustomerConversation, actor).order_by(CustomerConversation.updated_at.desc()).limit(100))
        return [service.conversation_json(session, row) for row in rows]


@router.get("/conversations/{conversation_id}")
def conversation(conversation_id: UUID, request: Request):
    with request.app.state.session_factory() as session:
        actor, _ = authenticate(request, session)
        return service.conversation_json(session, service.conversation_for(session, actor, conversation_id), detail=True)


@router.patch("/conversations/{conversation_id}")
def update_conversation(conversation_id: UUID, payload: ConversationInput, request: Request):
    with request.app.state.session_factory.begin() as session:
        actor, _ = authenticate(request, session, write=True)
        return service.update_conversation(session, actor, conversation_id, payload.model_dump())


@router.delete("/conversations/{conversation_id}", status_code=204)
def delete_conversation(conversation_id: UUID, request: Request):
    with request.app.state.session_factory.begin() as session:
        actor, _ = authenticate(request, session, write=True)
        service.delete_conversation(session, actor, conversation_id)
    return Response(status_code=204)


def _generate(request, actor, conversation_id):
    return service.generate(request.app.state.session_factory, actor, request.app.state.settings, conversation_id,
                            authorize=lambda session: authenticate(request, session, write=True))


@router.post("/mock/messages")
def mock_message(payload: MockMessageInput, request: Request):
    with request.app.state.session_factory.begin() as session:
        actor, _ = authenticate(request, session, write=True)
        result = service.receive(session, actor, payload.model_dump())
    if payload.generate_reply and not result["duplicate"]:
        try:
            result["auto_result"] = _generate(request, actor, UUID(result["conversation_id"]))
        except RuntimeError:
            result["auto_result"] = {"status": "failed", "message": "客服模型配置暂不可用，消息已保留。", "delivery": "mock_only"}
    return result


@router.post("/mock/conversations/{conversation_id}/generate")
def generate(conversation_id: UUID, payload: GenerateInput, request: Request):
    with request.app.state.session_factory() as session:
        actor, _ = authenticate(request, session, write=True)
    try:
        return _generate(request, actor, conversation_id)
    except RuntimeError:
        fail("CUSTOMER_MODEL_UNAVAILABLE", "客服模型配置暂不可用，请检查模型设置。", 409)


@router.post("/mock/conversations/{conversation_id}/reply")
def reply(conversation_id: UUID, payload: ReplyInput, request: Request):
    with request.app.state.session_factory.begin() as session:
        actor, _ = authenticate(request, session, write=True)
        return service.manual_reply(session, actor, conversation_id, payload.model_dump())


@router.post("/callbacks/{platform}")
def platform_callback(platform: str, request: Request):
    with request.app.state.session_factory() as session:
        authenticate(request, session, write=True)
    if platform not in service.PLATFORMS:
        fail("CUSTOMER_PLATFORM_UNSUPPORTED", "不支持的平台", 404)
    fail("CUSTOMER_PLATFORM_NOT_READY", "尚未配置官方客服授权、消息验签和发送接口，未接收或发送任何平台消息。", 503)
