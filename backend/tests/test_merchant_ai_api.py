from cryptography.fernet import Fernet
from pydantic import SecretStr
from sqlalchemy import select

from test_business_flow import system, owner, admin


def test_owner_model_settings_require_csrf_and_mask_keys_and_revisions(system, monkeypatch):
    from app.merchant_ai.models import MerchantModelProfile
    from app.merchant_ai import service
    sessions, settings, client = system
    settings.model_config_encryption_key = SecretStr(Fernet.generate_key().decode())
    monkeypatch.setattr(service, "validate_base_url", lambda _value: True)
    assert client.get("/api/v1/merchant-ai").status_code == 401
    headers = owner(client)
    data = {"expected_version": 0, "backend": "compatible", "enabled": True,
            "base_url": "https://api.deepseek.com", "model": "deepseek-flash", "api_key": "merchant-secret"}
    assert client.put("/api/v1/merchant-ai/customer_service", json=data).status_code == 403
    saved = client.put("/api/v1/merchant-ai/customer_service", headers=headers, json=data)
    assert saved.status_code == 200, saved.text
    assert saved.json()["configured"] is True
    assert "merchant-secret" not in saved.text
    assert "merchant-secret" not in client.get("/api/v1/merchant-ai").text
    assert client.put("/api/v1/merchant-ai/customer_service", headers=headers, json=data).status_code == 409
    with sessions() as session:
        row = session.scalar(select(MerchantModelProfile))
        assert row.api_key_ciphertext and "merchant-secret" not in row.api_key_ciphertext
    removed = client.request("DELETE", "/api/v1/merchant-ai/customer_service", headers=headers, json={"expected_version": 1})
    assert removed.status_code == 200 and removed.json()["version"] == 2
    assert not removed.json()["configured"] and not removed.json()["has_api_key"]
    admin(client)
    assert client.get("/api/v1/merchant-ai").status_code == 403


def test_text_only_deepseek_is_rejected_for_vision_and_local_models_require_installation(system, monkeypatch):
    from app.merchant_ai import service
    _, _, client = system
    monkeypatch.setattr(service, "validate_base_url", lambda _value: True)
    headers = owner(client)
    response = client.put("/api/v1/merchant-ai/vision", headers=headers,
        json={"expected_version": 0, "enabled": False, "base_url": "https://api.deepseek.com", "model": "deepseek-flash"})
    assert response.status_code == 422
    response = client.put("/api/v1/merchant-ai/asr", headers=headers,
        json={"expected_version": 0, "enabled": True, "backend": "local_whisper"})
    assert response.status_code == 409
