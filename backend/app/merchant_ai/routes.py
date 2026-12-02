from fastapi import APIRouter, Request

from ..identity import authenticate
from ..services.common import fail
from .provider import MerchantAIError, test_endpoint
from .service import (Capability, ProfileInput, VersionInput, clear_profile, config_json,
                      profile_for, resolve_model, save_profile)

router = APIRouter(prefix="/api/v1/merchant-ai")


@router.get("")
def get_profiles(request: Request):
    with request.app.state.session_factory() as session:
        actor, _ = authenticate(request, session)
        return config_json(session, request.app.state.settings, actor)


@router.put("/{capability}")
def put_profile(capability: Capability, payload: ProfileInput, request: Request):
    with request.app.state.session_factory.begin() as session:
        actor, _ = authenticate(request, session, write=True)
        return save_profile(session, actor, request.app.state.settings, capability, payload)


@router.delete("/{capability}")
def delete_profile(capability: Capability, payload: VersionInput, request: Request):
    with request.app.state.session_factory.begin() as session:
        actor, _ = authenticate(request, session, write=True)
        return clear_profile(session, actor, request.app.state.settings, capability, payload.expected_version)


@router.post("/{capability}/test")
def test_profile(capability: Capability, payload: VersionInput, request: Request):
    with request.app.state.session_factory() as session:
        actor, _ = authenticate(request, session, write=True)
        row = profile_for(session, actor.tenant_id, actor.store_id, capability)
        if not row or row.version != payload.expected_version:
            fail("MERCHANT_MODEL_CONFLICT", "请先保存当前设置，再测试", 409)
        try:
            endpoint = resolve_model(session, request.app.state.settings, actor.tenant_id, actor.store_id, capability)
        except MerchantAIError as exc:
            fail("MERCHANT_MODEL_UNAVAILABLE", str(exc), 409)
        if endpoint is None:
            fail("MERCHANT_MODEL_UNAVAILABLE", "请先启用当前门店的模型", 409)
    try:
        message = test_endpoint(endpoint, capability)
    except MerchantAIError as exc:
        fail("MERCHANT_MODEL_TEST_FAILED", str(exc), 502)
    return {"ok": True, "message": message}
