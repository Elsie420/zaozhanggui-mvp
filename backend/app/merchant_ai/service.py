from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr
from sqlalchemy import select

from ..chat.provider import ProviderError, decrypt_key, encrypt_key, validate_base_url
from ..models import Store
from ..services.common import audit, fail
from .models import MerchantModelProfile
from .provider import Endpoint, MerchantAIError, local_availability, local_endpoint

Capability = Literal["vision", "asr", "planner", "customer_service"]
CAPABILITIES = ("vision", "asr", "planner", "customer_service")


class ProfileInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: int = Field(ge=0)
    backend: Literal["compatible", "local_vision", "local_whisper"] = "compatible"
    enabled: bool = True
    base_url: str = Field(default="", max_length=500)
    model: str = Field(default="", max_length=160)
    api_key: SecretStr | None = Field(default=None, repr=False)
    clear_api_key: bool = False


class VersionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: int = Field(ge=0)


def profile_for(session, tenant_id, store_id, capability):
    return session.scalar(select(MerchantModelProfile).where(
        MerchantModelProfile.tenant_id == tenant_id, MerchantModelProfile.store_id == store_id,
        MerchantModelProfile.capability == capability))


def profile_json(row, settings, capability):
    ready = False
    if row and row.enabled:
        ready = bool(row.api_key_ciphertext and row.base_url and row.model) if row.backend == "compatible" else (
            local_availability(settings).get(row.backend, {}).get("available", False))
    return {
        "capability": capability, "version": row.version if row else 0,
        "backend": row.backend if row else "compatible", "enabled": bool(row and row.enabled),
        "configured": ready, "base_url": row.base_url if row else "", "model": row.model if row else "",
        "has_api_key": bool(row and row.api_key_ciphertext),
    }


def config_json(session, settings, actor):
    return {"profiles": [profile_json(profile_for(session, actor.tenant_id, actor.store_id, item), settings, item)
                         for item in CAPABILITIES], "availability": local_availability(settings)}


def _locked_profile(session, actor, capability, version):
    session.scalar(select(Store.id).where(Store.tenant_id == actor.tenant_id, Store.id == actor.store_id).with_for_update())
    row = profile_for(session, actor.tenant_id, actor.store_id, capability)
    if version != (row.version if row else 0):
        fail("MERCHANT_MODEL_CONFLICT", "模型配置已变更，请刷新后重试", 409)
    return row


def save_profile(session, actor, settings, capability, payload):
    current = _locked_profile(session, actor, capability, payload.expected_version)
    base_url, model = payload.base_url.strip().rstrip("/"), payload.model.strip()
    key = payload.api_key.get_secret_value().strip() if payload.api_key else ""
    if len(key) > 4000:
        fail("MERCHANT_MODEL_KEY", "API Key 不能超过 4000 个字符", 422)
    ciphertext = current.api_key_ciphertext if current else None
    if payload.clear_api_key:
        ciphertext = None
    elif key:
        try:
            ciphertext = encrypt_key(settings, key)
        except ProviderError:
            fail("MERCHANT_MODEL_ENCRYPTION", "服务端加密主密钥未正确配置，请联系部署人员", 409)
    if payload.backend == "compatible":
        if current and current.api_key_ciphertext and base_url != current.base_url and not payload.clear_api_key and not key:
            fail("MERCHANT_MODEL_NEW_ENDPOINT", "更换接口地址时请重新输入该服务的 API Key", 422)
        if not validate_base_url(base_url):
            fail("MERCHANT_MODEL_URL", "请输入可公网访问的 HTTPS 模型接口地址", 422)
        if not model:
            fail("MERCHANT_MODEL_NAME", "请填写模型名称", 422)
        from urllib.parse import urlsplit
        if urlsplit(base_url).hostname == "api.deepseek.com" and capability in {"vision", "asr"}:
            fail("MERCHANT_MODEL_CAPABILITY", "DeepSeek 文字接口不能用于画面分析或语音识别，请选择支持该能力的服务", 422)
        if payload.enabled and not ciphertext:
            fail("MERCHANT_MODEL_KEY", "启用模型前请配置当前门店的 API Key", 422)
    else:
        expected = "vision" if payload.backend == "local_vision" else "asr"
        if capability != expected:
            fail("MERCHANT_MODEL_CAPABILITY", "所选本地服务不支持这项能力", 422)
        try:
            endpoint = local_endpoint(settings, payload.backend, 0)
        except MerchantAIError as exc:
            fail("MERCHANT_MODEL_LOCAL_UNAVAILABLE", str(exc), 409)
        base_url, model, ciphertext = "", endpoint.model.rsplit("/", 1)[-1], None
    row = current or MerchantModelProfile(tenant_id=actor.tenant_id, store_id=actor.store_id, capability=capability)
    row.version = (current.version if current else 0) + 1
    row.backend, row.enabled = payload.backend, payload.enabled
    row.base_url, row.model, row.api_key_ciphertext = base_url, model, ciphertext
    session.add(row)
    session.flush()
    audit(session, actor, "MERCHANT_MODEL_SAVE", "merchant_model", row.id, details={"capability": capability})
    return profile_json(row, settings, capability)


def clear_profile(session, actor, settings, capability, version):
    row = _locked_profile(session, actor, capability, version)
    if row:
        # Keep the revision after deletion so an in-flight response cannot match a newly saved profile.
        row.version += 1
        row.enabled, row.api_key_ciphertext = False, None
        row.base_url, row.model, row.backend = "", "", "compatible"
        session.flush()
        audit(session, actor, "MERCHANT_MODEL_DELETE", "merchant_model", row.id)
    return profile_json(row, settings, capability)


def resolve_model(session, settings, tenant_id, store_id, capability):
    if capability not in CAPABILITIES:
        raise MerchantAIError("不支持的模型能力")
    row = profile_for(session, tenant_id, store_id, capability)
    if not row or not row.enabled:
        return None
    if row.backend != "compatible":
        expected = "vision" if row.backend == "local_vision" else "asr"
        if capability != expected:
            raise MerchantAIError("模型能力配置不正确")
        return local_endpoint(settings, row.backend, row.version)
    if not row.api_key_ciphertext:
        raise MerchantAIError("当前门店尚未配置模型密钥")
    try:
        key = decrypt_key(settings, row.api_key_ciphertext)
    except ProviderError:
        raise MerchantAIError("当前门店模型凭据无法解密，请检查服务端加密主密钥") from None
    return Endpoint(row.base_url, row.model, key, row.backend, row.version)
