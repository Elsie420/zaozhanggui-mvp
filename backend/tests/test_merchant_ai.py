import asyncio
import json
from time import monotonic
from types import SimpleNamespace
from uuid import uuid4

from cryptography.fernet import Fernet
from pydantic import SecretStr
import pytest
import httpx
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.chat.provider import encrypt_key
from app.merchant_ai import provider
from app.merchant_ai.models import MerchantModelProfile
from app.merchant_ai.provider import Endpoint, MerchantAIError, _normalise_transcript, chat_json
from app.merchant_ai.service import config_json, profile_for, resolve_model


def settings():
    return SimpleNamespace(model_config_encryption_key=SecretStr(Fernet.generate_key().decode()),
        media_api_key=SecretStr("platform-key-must-not-be-used"), merchant_local_vision_url=None,
        merchant_local_vision_model=None, merchant_local_asr_model_path=None)


def test_model_resolution_is_store_scoped_and_never_falls_back_to_platform_key():
    config = settings()
    engine = create_engine("sqlite://")
    MerchantModelProfile.__table__.create(engine)
    tenant, store, other_tenant, other_store = (uuid4() for _ in range(4))
    with Session(engine) as session:
        session.add(MerchantModelProfile(tenant_id=tenant, store_id=store, capability="customer_service",
            backend="compatible", enabled=True, base_url="https://api.deepseek.com", model="deepseek-flash",
            api_key_ciphertext=encrypt_key(config, "merchant-secret"), version=3))
        session.commit()
        assert resolve_model(session, config, other_tenant, store, "customer_service") is None
        assert resolve_model(session, config, tenant, other_store, "customer_service") is None
        assert resolve_model(session, config, tenant, store, "vision") is None
        endpoint = resolve_model(session, config, tenant, store, "customer_service")
        assert endpoint.api_key == "merchant-secret"
        assert endpoint.version == 3
        assert "merchant-secret" not in repr(endpoint)
        assert "merchant-secret" not in json.dumps(endpoint.snapshot)
        public = config_json(session, config, SimpleNamespace(tenant_id=tenant, store_id=store))
        assert "merchant-secret" not in json.dumps(public)
        assert "ciphertext" not in json.dumps(public)
        row = profile_for(session, tenant, store, "customer_service")
        row.enabled = False
        assert resolve_model(session, config, tenant, store, "customer_service") is None


def test_chat_rejects_malformed_provider_output_and_accepts_json_object(monkeypatch):
    endpoint = Endpoint("https://public.example/v1", "vision", "secret")
    for payload in ({}, {"choices": []}, {"choices": [{"message": {"content": "not JSON"}}]},
                    {"choices": [{"message": {"content": "[]"}}]}):
        monkeypatch.setattr(provider, "_response", lambda *_args, _payload=payload, **_kwargs: _payload)
        with pytest.raises(MerchantAIError, match="JSON"):
            chat_json(endpoint, [])
    monkeypatch.setattr(provider, "_response", lambda *_args, **_kwargs: {"choices": [{"message": {"content": '```json\n{"reply":"你好","handoff":false}\n```'}}]})
    assert chat_json(endpoint, [])["reply"] == "你好"


@pytest.mark.parametrize("capability", ["planner", "customer_service", "vision"])
def test_capability_probe_sends_text_as_string_and_vision_as_image_parts(monkeypatch, capability):
    received = []

    def respond(request):
        assert request.url.path == "/v1/chat/completions"
        body = json.loads(request.content)
        assert body["response_format"] == {"type": "json_object"}
        content = body["messages"][0]["content"]
        if capability == "vision":
            assert isinstance(content, list)
            assert [part["type"] for part in content] == ["text", "image_url"]
            assert content[1]["image_url"]["url"].startswith("data:image/png;base64,")
            answer = '{"color":"red"}'
        else:
            assert isinstance(content, str) and "JSON" in content
            answer = '{"ok":true}'
        received.append(body)
        return httpx.Response(200, json={"choices": [{"message": {"content": answer}}]})

    transport = httpx.MockTransport(respond)
    original_client = httpx.AsyncClient
    monkeypatch.setattr(provider.httpx, "AsyncClient", lambda **kwargs: original_client(transport=transport, **kwargs))
    monkeypatch.setattr(provider, "validate_base_url", lambda _value: True)
    result = provider.test_endpoint(Endpoint("https://public.example/v1", "test-model", "secret"), capability)
    assert result == ("画面理解测试通过" if capability == "vision" else "文字模型测试通过")
    assert len(received) == 1


def test_transcription_requires_finite_ordered_timestamps_and_marks_missing_timestamps():
    assert not _normalise_transcript({"text": "text"})["has_timestamps"]
    assert _normalise_transcript({"text": "你好", "segments": [{"start": 0, "end": 1, "text": "你好"}]})["has_timestamps"]
    for segments in ([{"start": float("nan"), "end": 2, "text": "x"}],
                     [{"start": 2, "end": 1, "text": "x"}],
                     [{"start": 4, "end": 5, "text": "x"}, {"start": 1, "end": 2, "text": "x"}],
                     [{"start": 0, "end": 1, "text": ["bad"]}]):
        with pytest.raises(MerchantAIError, match="时间轴"):
            _normalise_transcript({"text": "test", "segments": segments})


def test_slow_stream_obeys_absolute_deadline_and_errors_do_not_echo_credentials(monkeypatch):
    body = json.dumps({"choices": [{"message": {"content": '{"ok":true}'}}]}).encode()

    class DripStream(httpx.AsyncByteStream):
        async def __aiter__(self):
            for offset in range(0, len(body), 5):
                await asyncio.sleep(.025)
                yield body[offset:offset + 5]

    transport = httpx.MockTransport(lambda _request: httpx.Response(200, stream=DripStream()))
    original_client = httpx.AsyncClient
    monkeypatch.setattr(provider.httpx, "AsyncClient", lambda **kwargs: original_client(transport=transport, **kwargs))
    monkeypatch.setattr(provider, "validate_base_url", lambda _value: True)
    endpoint = Endpoint("https://public.example/v1", "test", "secret-value")
    started = monotonic()
    with pytest.raises(MerchantAIError) as error:
        chat_json(endpoint, [], timeout=.08)
    assert monotonic() - started < .5
    assert "secret-value" not in str(error.value)


def test_no_open_source_service_is_advertised_when_not_installed():
    available = provider.local_availability(settings())
    assert not available["local_vision"]["available"]
    assert not available["local_whisper"]["available"]
