from functools import lru_cache

from pathlib import Path
from urllib.parse import urlsplit

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_env: str = "development"
    database_url: str = "postgresql+psycopg://agent:agent@db:5432/agent"
    database_mode: str = "external"
    database_pool_size: int = Field(default=3, ge=1, le=10)
    database_max_overflow: int = Field(default=1, ge=0, le=5)
    session_secret: SecretStr = SecretStr("")
    app_public_origin: str = "http://localhost:8080"
    static_files_dir: str | None = None
    demo_only: bool = True
    mock_enabled: bool = True
    bootstrap_owner_login: str | None = None
    bootstrap_owner_password: SecretStr | None = None
    bootstrap_admin_login: str | None = None
    bootstrap_admin_password: SecretStr | None = None
    douyin_client_key: SecretStr | None = None
    douyin_client_secret: SecretStr | None = None
    douyin_credential_version: str = "NONE"
    fixtures_dir: Path = Path(__file__).resolve().parents[2] / "docs" / "contracts" / "douyin"
    llm_provider: str = "stub"
    llm_api_key: SecretStr | None = None
    llm_model: str = "deterministic"
    llm_base_url: str | None = None
    llm_timeout_seconds: float = 30.0
    llm_task_token_budget: int = 14_000
    llm_task_cost_budget: float = 0.50
    model_config_encryption_key: SecretStr | None = None
    merchant_local_vision_url: str | None = None
    merchant_local_vision_model: str | None = None
    merchant_local_asr_model_path: Path | None = None
    media_enabled: bool = False
    media_kill_switch: bool = False
    media_api_key: SecretStr | None = None
    media_base_url: str = "https://api.openai-next.com/v1"
    media_storage_dir: Path = Path("/mnt/workspace/zaozhanggui/media")
    media_image_model: str = "gpt-image-2"
    media_video_model: str = "MiniMax-H3"
    media_daily_call_limit: int = Field(default=20, ge=1, le=1000)
    media_storage_limit_mb: int = Field(default=2048, ge=100, le=102400)
    media_ffmpeg_threads: int = Field(default=1, ge=1, le=2)

    def validate_runtime(self) -> None:
        if len(self.session_secret.get_secret_value()) < 32:
            raise ValueError("SESSION_SECRET 至少需要 32 个字符")
        origin = urlsplit(self.app_public_origin)
        if (origin.scheme not in {"http", "https"} or not origin.hostname or origin.username
                or origin.password or origin.path not in {"", "/"} or origin.query or origin.fragment):
            raise ValueError("APP_PUBLIC_ORIGIN 必须为无路径的完整 HTTP/HTTPS 源地址")
        if self.app_env == "production" and origin.scheme != "https":
            raise ValueError("生产环境必须使用 HTTPS")
        if self.database_mode not in {"embedded", "external"}:
            raise ValueError("DATABASE_MODE 只能为 embedded 或 external")

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
