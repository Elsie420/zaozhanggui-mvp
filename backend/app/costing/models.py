"""Store-owned costing sheets and immutable calculation/confirmation snapshots."""
from datetime import datetime, timezone
from uuid import uuid4

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base


def utcnow():
    return datetime.now(timezone.utc)


class Scoped:
    id: Mapped[object] = mapped_column(sa.Uuid, primary_key=True, default=uuid4)
    tenant_id: Mapped[object] = mapped_column(sa.Uuid, nullable=False)
    store_id: Mapped[object] = mapped_column(sa.Uuid, nullable=False)
    created_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False,
                                               default=utcnow, server_default=sa.func.now())


class CostWorksheet(Scoped, Base):
    __tablename__ = "cost_worksheets"
    current_version: Mapped[int] = mapped_column(sa.BigInteger, nullable=False)
    current_content_hash: Mapped[str] = mapped_column(sa.CHAR(64), nullable=False)
    current_confirmation_id: Mapped[object | None] = mapped_column(sa.Uuid)
    updated_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False,
                                               default=utcnow, server_default=sa.func.now())
    __table_args__ = (
        sa.ForeignKeyConstraint(["tenant_id", "store_id"], ["stores.tenant_id", "stores.id"],
                                name="fk_costing_worksheets_store"),
        sa.UniqueConstraint("tenant_id", "store_id", "id", name="uq_costing_worksheets_scope"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "store_id", "id", "current_version", "current_content_hash"],
            ["cost_worksheet_versions.tenant_id", "cost_worksheet_versions.store_id",
             "cost_worksheet_versions.worksheet_id", "cost_worksheet_versions.version",
             "cost_worksheet_versions.content_hash"],
            deferrable=True, initially="DEFERRED", use_alter=True,
            name="fk_costing_worksheets_current_version"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "store_id", "id", "current_version", "current_content_hash", "current_confirmation_id"],
            ["cost_worksheet_confirmations.tenant_id", "cost_worksheet_confirmations.store_id",
             "cost_worksheet_confirmations.worksheet_id", "cost_worksheet_confirmations.version",
             "cost_worksheet_confirmations.content_hash", "cost_worksheet_confirmations.id"],
            deferrable=True, initially="DEFERRED", use_alter=True,
            name="fk_costing_worksheets_current_confirmation"),
        sa.CheckConstraint("current_version > 0", name="ck_costing_worksheets_version"),
        sa.CheckConstraint("current_content_hash ~ '^[0-9a-f]{64}$'", name="ck_costing_worksheets_hash"),
        sa.Index("ix_costing_worksheets_store_updated", "tenant_id", "store_id", "updated_at"),
    )


class CostWorksheetVersion(Scoped, Base):
    __tablename__ = "cost_worksheet_versions"
    worksheet_id: Mapped[object] = mapped_column(sa.Uuid, nullable=False)
    version: Mapped[int] = mapped_column(sa.BigInteger, nullable=False)
    schema_version: Mapped[str] = mapped_column(sa.String(32), nullable=False)
    rule_version: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    content_hash: Mapped[str] = mapped_column(sa.CHAR(64), nullable=False)
    data: Mapped[dict] = mapped_column(JSONB, nullable=False)
    calculation: Mapped[dict] = mapped_column(JSONB, nullable=False)
    created_by: Mapped[object] = mapped_column(sa.Uuid, nullable=False)
    __table_args__ = (
        sa.ForeignKeyConstraint(["tenant_id", "store_id", "worksheet_id"],
                                ["cost_worksheets.tenant_id", "cost_worksheets.store_id", "cost_worksheets.id"],
                                name="fk_costing_versions_worksheet"),
        sa.ForeignKeyConstraint(["tenant_id", "store_id", "created_by"],
                                ["memberships.tenant_id", "memberships.store_id", "memberships.user_id"],
                                name="fk_costing_versions_creator"),
        sa.UniqueConstraint("tenant_id", "store_id", "worksheet_id", "version", name="uq_costing_versions_number"),
        sa.UniqueConstraint("tenant_id", "store_id", "worksheet_id", "version", "content_hash",
                            name="uq_costing_versions_hash"),
        sa.CheckConstraint("version > 0", name="ck_costing_versions_version"),
        sa.CheckConstraint("content_hash ~ '^[0-9a-f]{64}$'", name="ck_costing_versions_hash"),
        sa.CheckConstraint("jsonb_typeof(data) = 'object' AND jsonb_typeof(calculation) = 'object'",
                           name="ck_costing_versions_data"),
    )


class CostWorksheetConfirmation(Scoped, Base):
    __tablename__ = "cost_worksheet_confirmations"
    worksheet_id: Mapped[object] = mapped_column(sa.Uuid, nullable=False)
    version: Mapped[int] = mapped_column(sa.BigInteger, nullable=False)
    content_hash: Mapped[str] = mapped_column(sa.CHAR(64), nullable=False)
    confirmed_by: Mapped[object] = mapped_column(sa.Uuid, nullable=False)
    __table_args__ = (
        sa.ForeignKeyConstraint(["tenant_id", "store_id", "worksheet_id", "version", "content_hash"],
                                ["cost_worksheet_versions.tenant_id", "cost_worksheet_versions.store_id",
                                 "cost_worksheet_versions.worksheet_id", "cost_worksheet_versions.version",
                                 "cost_worksheet_versions.content_hash"], name="fk_costing_confirmations_version"),
        sa.ForeignKeyConstraint(["tenant_id", "store_id", "confirmed_by"],
                                ["memberships.tenant_id", "memberships.store_id", "memberships.user_id"],
                                name="fk_costing_confirmations_actor"),
        sa.UniqueConstraint("tenant_id", "store_id", "worksheet_id", "version", name="uq_costing_confirmations_version"),
        sa.UniqueConstraint("tenant_id", "store_id", "worksheet_id", "version", "content_hash", "id",
                            name="uq_costing_confirmations_pointer"),
        sa.CheckConstraint("version > 0", name="ck_costing_confirmations_version"),
        sa.CheckConstraint("content_hash ~ '^[0-9a-f]{64}$'", name="ck_costing_confirmations_hash"),
    )
