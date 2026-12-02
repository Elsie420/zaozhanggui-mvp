import os
import pytest

from app.config import Settings


def test_settings_load_model_configuration_from_environment(monkeypatch):
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://test:test@db/test")
    monkeypatch.setenv("LLM_PROVIDER", "stub")
    monkeypatch.setenv("LLM_MODEL", "deterministic")
    monkeypatch.setenv("LLM_TASK_TOKEN_BUDGET", "1200")
    monkeypatch.setenv("LLM_TASK_COST_BUDGET", "0.25")
    monkeypatch.setenv("LLM_API_KEY", "test-secret")

    settings = Settings()

    assert settings.app_env == "test"
    assert settings.database_url.endswith("/test")
    assert settings.llm_provider == "stub"
    assert settings.llm_model == "deterministic"
    assert settings.llm_task_token_budget == 1200
    assert settings.llm_task_cost_budget == 0.25
    assert settings.llm_api_key.get_secret_value() == "test-secret"
    assert "test-secret" not in repr(settings)


def test_runtime_rejects_missing_secret_and_invalid_origin():
    settings = Settings(_env_file=None, session_secret="", app_public_origin="http://localhost:8080")
    with pytest.raises(ValueError, match="SESSION_SECRET"):
        settings.validate_runtime()
    settings = Settings(_env_file=None, session_secret="x"*40, app_public_origin="https://example.com/app")
    with pytest.raises(ValueError, match="APP_PUBLIC_ORIGIN"):
        settings.validate_runtime()
    settings = Settings(_env_file=None, session_secret="x"*40, app_public_origin="http://example.com", app_env="production")
    with pytest.raises(ValueError, match="HTTPS"):
        settings.validate_runtime()


def test_packaged_fixtures_resolve_independently_of_working_directory():
    assert (Settings(_env_file=None).fixtures_dir / "manifest.json").is_file()
