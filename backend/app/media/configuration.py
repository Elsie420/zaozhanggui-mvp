"""Database-backed, administrator-managed media model configuration."""
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from ..chat.provider import ProviderError, decrypt_key, encrypt_key, validate_base_url
from ..services.common import fail
from .models import MediaModelConfig

DEFAULT_BASE_URL = "https://api.openai-next.com/v1"
DEFAULT_IMAGE_MODEL = "gpt-image-2"
DEFAULT_VIDEO_MODEL = "MiniMax-H3"


class MediaModelConfigInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: int = Field(ge=0)
    enabled: bool
    base_url: str = Field(min_length=1, max_length=500)
    image_model: str = Field(min_length=1, max_length=160)
    video_model: str = Field(min_length=1, max_length=160)
    api_key: str | None = Field(default=None, max_length=4000)
    clear_api_key: bool = False


def config_json(row, settings):
    return {
        "version": row.version if row else 0,
        "enabled": (row.enabled if row else settings.media_enabled) and not settings.media_kill_switch,
        "base_url": row.base_url if row else DEFAULT_BASE_URL,
        "image_model": row.image_model if row else DEFAULT_IMAGE_MODEL,
        "video_model": row.video_model if row else DEFAULT_VIDEO_MODEL,
        "has_api_key": bool(row.api_key_ciphertext) if row else bool(settings.media_api_key),
        "runtime_override": bool(settings.media_kill_switch),
    }


def current_config(session):
    return session.get(MediaModelConfig, 1)


def runtime_settings(session, settings):
    row = current_config(session)
    if row is None:
        return settings
    api_key = None
    if row.api_key_ciphertext:
        try:
            from pydantic import SecretStr
            api_key = SecretStr(decrypt_key(settings, row.api_key_ciphertext))
        except ProviderError:
            api_key = None
    return settings.model_copy(update={
        "media_enabled": row.enabled and not settings.media_kill_switch,
        "media_api_key": api_key,
        "media_base_url": row.base_url,
        "media_image_model": row.image_model,
        "media_video_model": row.video_model,
    })


def save_config(session, actor, settings, payload):
    current = current_config(session)
    version = current.version if current else 0
    if payload.expected_version != version:
        fail("MEDIA_CONFIG_CONFLICT", "内容创作模型配置已更新，请刷新后重试", 409)
    base_url = payload.base_url.strip().rstrip("/")
    if not validate_base_url(base_url):
        fail("MEDIA_MODEL_URL_UNSAFE", "模型地址必须为可公网访问的 HTTPS 地址", 422)
    image_model, video_model = payload.image_model.strip(), payload.video_model.strip()
    if not image_model or not video_model:
        fail("MEDIA_MODEL_REQUIRED", "请分别填写图片模型和视频模型名称", 422)
    ciphertext = current.api_key_ciphertext if current else None
    if payload.clear_api_key:
        ciphertext = None
    elif payload.api_key and payload.api_key.strip():
        try:
            ciphertext = encrypt_key(settings, payload.api_key.strip())
        except ProviderError as exc:
            fail("MEDIA_CONFIG_ENCRYPTION_REQUIRED", str(exc), 409)
    row = current or MediaModelConfig(id=1)
    row.version = version + 1
    row.enabled = payload.enabled
    row.base_url = base_url
    row.image_model = image_model
    row.video_model = video_model
    row.api_key_ciphertext = ciphertext
    row.updated_by = actor.user_id
    session.add(row)
    session.flush()
    return row
