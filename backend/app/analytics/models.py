from datetime import datetime, timezone
from uuid import uuid4

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base


class AnalyticsDaily(Base):
    __tablename__ = "analytics_daily"
    id: Mapped[object] = mapped_column(sa.Uuid, primary_key=True, default=uuid4)
    tenant_id: Mapped[object] = mapped_column(sa.Uuid, nullable=False)
    store_id: Mapped[object] = mapped_column(sa.Uuid, nullable=False)
    outlet: Mapped[str] = mapped_column(sa.String(60), nullable=False)
    industry: Mapped[str] = mapped_column(sa.String(32), nullable=False)
    platform: Mapped[str] = mapped_column(sa.String(40), nullable=False)
    business_date: Mapped[object] = mapped_column(sa.Date, nullable=False)
    data: Mapped[dict] = mapped_column(JSONB, nullable=False)
    content_hash: Mapped[str] = mapped_column(sa.CHAR(64), nullable=False)
    version: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=1)
    updated_by: Mapped[object] = mapped_column(sa.Uuid, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False,
        default=lambda: datetime.now(timezone.utc), server_default=sa.func.now())
    __table_args__ = (
        sa.ForeignKeyConstraint(["tenant_id", "store_id"], ["stores.tenant_id", "stores.id"], name="fk_analytics_daily_store"),
        sa.ForeignKeyConstraint(["tenant_id", "store_id", "updated_by"],
            ["memberships.tenant_id", "memberships.store_id", "memberships.user_id"], name="fk_analytics_daily_actor"),
        sa.UniqueConstraint("tenant_id", "store_id", "outlet", "platform", "business_date", name="uq_analytics_daily_key"),
        sa.CheckConstraint("version > 0", name="ck_analytics_daily_version"),
        sa.CheckConstraint("content_hash ~ '^[0-9a-f]{64}$'", name="ck_analytics_daily_hash"),
        sa.CheckConstraint("jsonb_typeof(data) = 'object'", name="ck_analytics_daily_data"),
        sa.Index("ix_analytics_daily_scope_date", "tenant_id", "store_id", "business_date"),
    )


class AnalyticsImport(Base):
    __tablename__ = "analytics_imports"
    id: Mapped[object] = mapped_column(sa.Uuid, primary_key=True, default=uuid4)
    tenant_id: Mapped[object] = mapped_column(sa.Uuid, nullable=False)
    store_id: Mapped[object] = mapped_column(sa.Uuid, nullable=False)
    preview_hash: Mapped[str] = mapped_column(sa.CHAR(64), nullable=False)
    payload_hash: Mapped[str] = mapped_column(sa.CHAR(64), nullable=False)
    result: Mapped[dict] = mapped_column(JSONB, nullable=False)
    imported_by: Mapped[object] = mapped_column(sa.Uuid, nullable=False)
    created_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False,
        default=lambda: datetime.now(timezone.utc), server_default=sa.func.now())
    __table_args__ = (
        sa.ForeignKeyConstraint(["tenant_id", "store_id"], ["stores.tenant_id", "stores.id"], name="fk_analytics_import_store"),
        sa.ForeignKeyConstraint(["tenant_id", "store_id", "imported_by"],
            ["memberships.tenant_id", "memberships.store_id", "memberships.user_id"], name="fk_analytics_import_actor"),
        sa.UniqueConstraint("tenant_id", "store_id", "preview_hash", name="uq_analytics_import_preview"),
    )
