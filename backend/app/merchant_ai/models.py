from datetime import datetime, timezone
from uuid import uuid4

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base


class MerchantModelProfile(Base):
    __tablename__ = "merchant_model_profiles"
    id: Mapped[object] = mapped_column(sa.Uuid, primary_key=True, default=uuid4)
    tenant_id: Mapped[object] = mapped_column(sa.Uuid, nullable=False)
    store_id: Mapped[object] = mapped_column(sa.Uuid, nullable=False)
    capability: Mapped[str] = mapped_column(sa.String(24), nullable=False)
    backend: Mapped[str] = mapped_column(sa.String(24), nullable=False, default="compatible")
    enabled: Mapped[bool] = mapped_column(sa.Boolean, nullable=False, default=False)
    base_url: Mapped[str] = mapped_column(sa.String(500), nullable=False, default="")
    model: Mapped[str] = mapped_column(sa.String(160), nullable=False, default="")
    api_key_ciphertext: Mapped[str | None] = mapped_column(sa.Text)
    version: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=1)
    updated_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False,
        default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))
    __table_args__ = (
        sa.ForeignKeyConstraint(["tenant_id", "store_id"], ["stores.tenant_id", "stores.id"], name="fk_merchant_model_store"),
        sa.UniqueConstraint("tenant_id", "store_id", "capability", name="uq_merchant_model_capability"),
        sa.CheckConstraint("capability IN ('vision','asr','planner','customer_service')", name="ck_merchant_model_capability"),
        sa.CheckConstraint("backend IN ('compatible','local_vision','local_whisper')", name="ck_merchant_model_backend"),
        sa.CheckConstraint("version > 0", name="ck_merchant_model_version"),
    )
