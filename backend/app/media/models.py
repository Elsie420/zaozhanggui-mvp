"""Media has store scope and its own queue, steps and durable asset records."""
from datetime import datetime, timezone
from uuid import uuid4

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base


def utcnow():
    return datetime.now(timezone.utc)


class MediaModelConfig(Base):
    """Single administrator-managed config for image and video generation."""
    __tablename__ = "media_model_config"
    id: Mapped[int] = mapped_column(sa.SmallInteger, primary_key=True, default=1)
    version: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=1, server_default="1")
    enabled: Mapped[bool] = mapped_column(sa.Boolean, nullable=False, default=False, server_default=sa.false())
    base_url: Mapped[str] = mapped_column(sa.String(500), nullable=False, default="https://api.openai-next.com/v1",
                                          server_default="https://api.openai-next.com/v1")
    image_model: Mapped[str] = mapped_column(sa.String(160), nullable=False, default="gpt-image-2",
                                             server_default="gpt-image-2")
    video_model: Mapped[str] = mapped_column(sa.String(160), nullable=False, default="MiniMax-H3",
                                             server_default="MiniMax-H3")
    api_key_ciphertext: Mapped[str | None] = mapped_column(sa.Text)
    updated_by: Mapped[object | None] = mapped_column(sa.Uuid)
    updated_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False,
                                                 default=utcnow, server_default=sa.func.now())
    __table_args__ = (
        sa.CheckConstraint("id = 1", name="ck_media_model_config_singleton"),
        sa.CheckConstraint("version > 0", name="ck_media_model_config_version"),
        sa.ForeignKeyConstraint(["updated_by"], ["users.id"], name="fk_media_model_config_admin"),
    )


class Scoped:
    id: Mapped[object] = mapped_column(sa.Uuid, primary_key=True, default=uuid4)
    tenant_id: Mapped[object] = mapped_column(sa.Uuid, nullable=False)
    store_id: Mapped[object] = mapped_column(sa.Uuid, nullable=False)
    created_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), default=utcnow, server_default=sa.func.now())


class MediaWork(Scoped, Base):
    __tablename__ = "media_works"
    kind: Mapped[str] = mapped_column(sa.String(16))
    status: Mapped[str] = mapped_column(sa.String(16), default="queued", server_default="queued")
    title: Mapped[str] = mapped_column(sa.String(40))
    selling_points: Mapped[str] = mapped_column(sa.String(150), default="", server_default="")
    price_text: Mapped[str] = mapped_column(sa.String(30), default="", server_default="")
    assets: Mapped[list] = mapped_column(JSONB, default=list, server_default=sa.text("'[]'::jsonb"))
    allow_ai: Mapped[bool] = mapped_column(sa.Boolean, default=True)
    package_id: Mapped[object | None] = mapped_column(sa.Uuid, nullable=True)
    progress: Mapped[int] = mapped_column(sa.Integer, default=0, server_default="0")
    error: Mapped[str | None] = mapped_column(sa.String(500), nullable=True)
    outputs: Mapped[dict] = mapped_column(JSONB, default=dict, server_default=sa.text("'{}'::jsonb"))
    editing: Mapped[dict] = mapped_column(JSONB, default=dict, server_default=sa.text("'{}'::jsonb"))
    revision: Mapped[int] = mapped_column(sa.Integer, default=1, server_default="1")
    updated_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), default=utcnow, onupdate=utcnow, server_default=sa.func.now())
    __table_args__ = (
        sa.ForeignKeyConstraint(["tenant_id", "store_id"], ["stores.tenant_id", "stores.id"], ondelete="RESTRICT", name="fk_media_works_store"),
        sa.UniqueConstraint("tenant_id", "store_id", "id", name="uq_media_works_scope"),
        sa.CheckConstraint("kind IN ('image','video')", name="ck_media_works_kind"),
        sa.CheckConstraint("status IN ('queued','running','succeeded','failed','unknown')", name="ck_media_works_status"),
        sa.CheckConstraint("progress BETWEEN 0 AND 100 AND revision > 0", name="ck_media_works_progress"),
        sa.CheckConstraint("jsonb_typeof(assets)='array' AND jsonb_typeof(outputs)='object'", name="ck_media_works_json"),
        sa.Index("ix_media_works_queue", "status", "created_at"),
        sa.Index("ix_media_works_store_created", "tenant_id", "store_id", "created_at"),
    )


class MediaAsset(Scoped, Base):
    __tablename__ = "media_assets"
    work_id: Mapped[object | None] = mapped_column(sa.Uuid, nullable=True)
    kind: Mapped[str] = mapped_column(sa.String(16))
    filename: Mapped[str] = mapped_column(sa.String(160))
    storage_key: Mapped[str] = mapped_column(sa.String(80), unique=True)
    content_type: Mapped[str] = mapped_column(sa.String(40))
    size_bytes: Mapped[int] = mapped_column(sa.BigInteger)
    sha256: Mapped[str] = mapped_column(sa.CHAR(64))
    role: Mapped[str] = mapped_column(sa.String(24), default="upload", server_default="upload")
    __table_args__ = (
        sa.ForeignKeyConstraint(["tenant_id", "store_id"], ["stores.tenant_id", "stores.id"], ondelete="RESTRICT", name="fk_media_assets_store"),
        sa.ForeignKeyConstraint(["tenant_id", "store_id", "work_id"], ["media_works.tenant_id", "media_works.store_id", "media_works.id"], ondelete="RESTRICT", name="fk_media_assets_work"),
        sa.UniqueConstraint("tenant_id", "store_id", "id", name="uq_media_assets_scope"),
        sa.CheckConstraint("kind IN ('image','video') AND size_bytes BETWEEN 1 AND 52428800", name="ck_media_assets_kind_size"),
        sa.CheckConstraint("role IN ('upload','background','shot','output','cover')", name="ck_media_assets_role"),
    )


class MediaStep(Scoped, Base):
    __tablename__ = "media_steps"
    work_id: Mapped[object] = mapped_column(sa.Uuid)
    step_key: Mapped[str] = mapped_column(sa.String(24))
    status: Mapped[str] = mapped_column(sa.String(16))
    budget_date: Mapped[object] = mapped_column(sa.Date)
    provider_request_id: Mapped[str | None] = mapped_column(sa.String(200), nullable=True)
    result: Mapped[dict] = mapped_column(JSONB, default=dict, server_default=sa.text("'{}'::jsonb"))
    asset_id: Mapped[object | None] = mapped_column(sa.Uuid, nullable=True)
    __table_args__ = (
        sa.ForeignKeyConstraint(["tenant_id", "store_id", "work_id"], ["media_works.tenant_id", "media_works.store_id", "media_works.id"], ondelete="RESTRICT", name="fk_media_steps_work"),
        sa.ForeignKeyConstraint(["tenant_id", "store_id", "asset_id"], ["media_assets.tenant_id", "media_assets.store_id", "media_assets.id"], ondelete="RESTRICT", name="fk_media_steps_asset"),
        sa.UniqueConstraint("work_id", "step_key", name="uq_media_steps_work_key"),
        sa.CheckConstraint("step_key IN ('image_background','video_shot')", name="ck_media_steps_key"),
        sa.CheckConstraint("status IN ('submitting','polling','received','succeeded','failed','unknown')", name="ck_media_steps_status"),
        sa.Index("ix_media_steps_budget", "tenant_id", "store_id", "budget_date"),
    )


class MediaPreference(Scoped, Base):
    __tablename__ = "media_preferences"
    version: Mapped[int] = mapped_column(sa.Integer, default=1, server_default="1")
    preferences: Mapped[dict] = mapped_column(JSONB, default=dict, server_default=sa.text("'{}'::jsonb"))
    notes: Mapped[str] = mapped_column(sa.Text, default="", server_default="")
    __table_args__ = (
        sa.ForeignKeyConstraint(["tenant_id", "store_id"], ["stores.tenant_id", "stores.id"], ondelete="CASCADE", name="fk_media_preferences_store"),
        sa.UniqueConstraint("tenant_id", "store_id", name="uq_media_preferences_store"),
        sa.CheckConstraint("version > 0 AND jsonb_typeof(preferences)='object'", name="ck_media_preferences_valid"),
    )
