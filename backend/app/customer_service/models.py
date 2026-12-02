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
    created_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False, default=utcnow, server_default=sa.func.now())


class CustomerConversation(Scoped, Base):
    __tablename__ = "customer_conversations"
    platform: Mapped[str] = mapped_column(sa.String(24), nullable=False)
    account_id: Mapped[str] = mapped_column(sa.String(128), nullable=False)
    customer_id: Mapped[str] = mapped_column(sa.String(128), nullable=False)
    customer_name: Mapped[str] = mapped_column(sa.String(80), nullable=False)
    memory: Mapped[str] = mapped_column(sa.String(2000), nullable=False, default="", server_default="")
    auto_reply: Mapped[bool] = mapped_column(sa.Boolean, nullable=False, default=True, server_default=sa.true())
    revision: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=1, server_default="1")
    next_sequence: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=1, server_default="1")
    updated_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False, default=utcnow, server_default=sa.func.now())
    __table_args__ = (
        sa.ForeignKeyConstraint(["tenant_id", "store_id"], ["stores.tenant_id", "stores.id"], name="fk_customer_conversations_store"),
        sa.UniqueConstraint("tenant_id", "store_id", "id", name="uq_customer_conversations_scope"),
        sa.UniqueConstraint("tenant_id", "store_id", "platform", "account_id", "customer_id", name="uq_customer_conversations_customer"),
        sa.CheckConstraint("platform IN ('douyin','meituan','taobao-shangou')", name="ck_customer_conversations_platform"),
        sa.CheckConstraint("revision > 0 AND next_sequence > 0", name="ck_customer_conversations_revision"),
        sa.Index("ix_customer_conversations_store", "tenant_id", "store_id", "updated_at"),
    )


class CustomerMessage(Scoped, Base):
    __tablename__ = "customer_messages"
    conversation_id: Mapped[object] = mapped_column(sa.Uuid, nullable=False)
    external_id: Mapped[str] = mapped_column(sa.String(200), nullable=False)
    sequence: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    role: Mapped[str] = mapped_column(sa.String(24), nullable=False)
    text: Mapped[str] = mapped_column(sa.String(4000), nullable=False)
    __table_args__ = (
        sa.ForeignKeyConstraint(["tenant_id", "store_id", "conversation_id"], ["customer_conversations.tenant_id", "customer_conversations.store_id", "customer_conversations.id"], ondelete="CASCADE", name="fk_customer_messages_conversation"),
        sa.UniqueConstraint("tenant_id", "store_id", "conversation_id", "id", name="uq_customer_messages_scope"),
        sa.UniqueConstraint("conversation_id", "sequence", name="uq_customer_messages_sequence"),
        sa.UniqueConstraint("tenant_id", "store_id", "conversation_id", "external_id", name="uq_customer_messages_event"),
        sa.CheckConstraint("role IN ('customer','staff','assistant','handoff_rule')", name="ck_customer_messages_role"),
        sa.Index("ix_customer_messages_conversation", "conversation_id", "sequence"),
    )


class CustomerSettings(Scoped, Base):
    __tablename__ = "customer_settings"
    data: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default=sa.text("'{}'::jsonb"))
    revision: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=1, server_default="1")
    __table_args__ = (
        sa.ForeignKeyConstraint(["tenant_id", "store_id"], ["stores.tenant_id", "stores.id"], name="fk_customer_settings_store"),
        sa.UniqueConstraint("tenant_id", "store_id", name="uq_customer_settings_store"),
        sa.CheckConstraint("revision > 0 AND jsonb_typeof(data)='object'", name="ck_customer_settings_data"),
    )


class CustomerReplyJob(Scoped, Base):
    __tablename__ = "customer_reply_jobs"
    conversation_id: Mapped[object] = mapped_column(sa.Uuid, nullable=False)
    message_id: Mapped[object] = mapped_column(sa.Uuid, nullable=False)
    token: Mapped[object] = mapped_column(sa.Uuid, nullable=False, default=uuid4)
    state: Mapped[str] = mapped_column(sa.String(16), nullable=False, default="processing")
    conversation_revision: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    settings_revision: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    model_snapshot: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default=sa.text("'{}'::jsonb"))
    started_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False, default=utcnow, server_default=sa.func.now())
    __table_args__ = (
        sa.ForeignKeyConstraint(["tenant_id", "store_id", "conversation_id"], ["customer_conversations.tenant_id", "customer_conversations.store_id", "customer_conversations.id"], ondelete="CASCADE", name="fk_customer_reply_jobs_conversation"),
        sa.ForeignKeyConstraint(["tenant_id", "store_id", "conversation_id", "message_id"], ["customer_messages.tenant_id", "customer_messages.store_id", "customer_messages.conversation_id", "customer_messages.id"], ondelete="CASCADE", name="fk_customer_reply_jobs_message"),
        sa.UniqueConstraint("conversation_id", "message_id", name="uq_customer_reply_jobs_message"),
        sa.CheckConstraint("state IN ('processing','done','failed','discarded','unknown')", name="ck_customer_reply_jobs_state"),
    )
