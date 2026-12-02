from datetime import datetime, timezone
from uuid import uuid4

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base


def utcnow():
    return datetime.now(timezone.utc)


class ChatConversation(Base):
    __tablename__ = "chat_conversations"
    id: Mapped[object] = mapped_column(sa.Uuid, primary_key=True, default=uuid4)
    tenant_id: Mapped[object] = mapped_column(sa.Uuid, nullable=False)
    store_id: Mapped[object] = mapped_column(sa.Uuid, nullable=False)
    owner_user_id: Mapped[object] = mapped_column(sa.Uuid, nullable=False)
    title: Mapped[str] = mapped_column(sa.String(160), nullable=False, default="新对话")
    active: Mapped[bool] = mapped_column(sa.Boolean, nullable=False, default=True, server_default=sa.true())
    created_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False, default=utcnow, server_default=sa.func.now())
    updated_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow, server_default=sa.func.now())
    row_version: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=1, server_default="1")
    __table_args__ = (
        sa.ForeignKeyConstraint(["tenant_id", "store_id"], ["stores.tenant_id", "stores.id"], name="fk_chat_conversations_store"),
        sa.ForeignKeyConstraint(["owner_user_id"], ["users.id"], name="fk_chat_conversations_owner"),
        sa.UniqueConstraint("tenant_id", "store_id", "id", name="uq_chat_conversations_tenant_store_id"),
        sa.CheckConstraint("row_version > 0", name="ck_chat_conversations_version"),
        sa.Index("ix_chat_conversations_owner", "tenant_id", "store_id", "owner_user_id", "updated_at"),
    )


class ChatMessage(Base):
    __tablename__ = "chat_messages"
    id: Mapped[object] = mapped_column(sa.Uuid, primary_key=True, default=uuid4)
    conversation_id: Mapped[object] = mapped_column(sa.Uuid, nullable=False)
    tenant_id: Mapped[object] = mapped_column(sa.Uuid, nullable=False)
    store_id: Mapped[object] = mapped_column(sa.Uuid, nullable=False)
    sequence: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    role: Mapped[str] = mapped_column(sa.String(16), nullable=False)
    text: Mapped[str] = mapped_column(sa.String(4000), nullable=False)
    status: Mapped[str] = mapped_column(sa.String(16), nullable=False, default="succeeded")
    execution_mode: Mapped[str | None] = mapped_column(sa.String(16))
    fallback_reason: Mapped[str | None] = mapped_column(sa.String(500))
    platform: Mapped[str] = mapped_column(sa.String(40), nullable=False)
    mode: Mapped[str] = mapped_column(sa.String(16), nullable=False)
    source_scope_id: Mapped[object | None] = mapped_column(sa.Uuid)
    task_id: Mapped[object | None] = mapped_column(sa.Uuid)
    cards: Mapped[list] = mapped_column(JSONB, nullable=False, default=list, server_default=sa.text("'[]'::jsonb"))
    request_hash: Mapped[str | None] = mapped_column(sa.CHAR(64))
    model_config_snapshot: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default=sa.text("'{}'::jsonb"))
    created_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False, default=utcnow, server_default=sa.func.now())
    __table_args__ = (
        sa.ForeignKeyConstraint(["tenant_id", "store_id", "conversation_id"], ["chat_conversations.tenant_id", "chat_conversations.store_id", "chat_conversations.id"], name="fk_chat_messages_conversation"),
        sa.ForeignKeyConstraint(["tenant_id", "store_id", "source_scope_id"], ["source_scopes.tenant_id", "source_scopes.store_id", "source_scopes.id"], name="fk_chat_messages_source"),
        sa.ForeignKeyConstraint(["tenant_id", "store_id", "task_id"], ["tasks.tenant_id", "tasks.store_id", "tasks.id"], name="fk_chat_messages_task"),
        sa.UniqueConstraint("conversation_id", "sequence", name="uq_chat_messages_sequence"),
        sa.CheckConstraint("role IN ('user','assistant')", name="ck_chat_messages_role"),
        sa.CheckConstraint("status IN ('queued','running','waiting','succeeded','partial','failed')", name="ck_chat_messages_status"),
        sa.CheckConstraint("mode IN ('MOCK','LIVE')", name="ck_chat_messages_mode"),
        sa.Index("ix_chat_messages_conversation", "conversation_id", "sequence"),
    )


class ChatSendKey(Base):
    __tablename__ = "chat_send_keys"
    id: Mapped[object] = mapped_column(sa.Uuid, primary_key=True, default=uuid4)
    conversation_id: Mapped[object] = mapped_column(sa.Uuid, nullable=False)
    owner_user_id: Mapped[object] = mapped_column(sa.Uuid, nullable=False)
    key_hash: Mapped[str] = mapped_column(sa.CHAR(64), nullable=False)
    request_hash: Mapped[str] = mapped_column(sa.CHAR(64), nullable=False)
    user_message_id: Mapped[object] = mapped_column(sa.Uuid, nullable=False)
    assistant_message_id: Mapped[object] = mapped_column(sa.Uuid, nullable=False)
    created_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False, default=utcnow, server_default=sa.func.now())
    __table_args__ = (
        sa.ForeignKeyConstraint(["conversation_id"], ["chat_conversations.id"], name="fk_chat_send_keys_conversation"),
        sa.UniqueConstraint("conversation_id", "owner_user_id", "key_hash", name="uq_chat_send_key"),
    )


class ChatAction(Base):
    __tablename__ = "chat_actions"
    id: Mapped[object] = mapped_column(sa.Uuid, primary_key=True, default=uuid4)
    tenant_id: Mapped[object] = mapped_column(sa.Uuid, nullable=False)
    store_id: Mapped[object] = mapped_column(sa.Uuid, nullable=False)
    source_scope_id: Mapped[object] = mapped_column(sa.Uuid, nullable=False)
    conversation_id: Mapped[object] = mapped_column(sa.Uuid, nullable=False)
    owner_user_id: Mapped[object] = mapped_column(sa.Uuid, nullable=False)
    action_type: Mapped[str] = mapped_column(sa.String(32), nullable=False)
    object_id: Mapped[object] = mapped_column(sa.Uuid, nullable=False)
    object_version: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    summary_hash: Mapped[str] = mapped_column(sa.CHAR(64), nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    __table_args__ = (
        sa.ForeignKeyConstraint(["tenant_id", "store_id"], ["stores.tenant_id", "stores.id"], name="fk_chat_actions_store"),
        sa.ForeignKeyConstraint(["tenant_id", "store_id", "source_scope_id"], ["source_scopes.tenant_id", "source_scopes.store_id", "source_scopes.id"], name="fk_chat_actions_source"),
        sa.ForeignKeyConstraint(["conversation_id"], ["chat_conversations.id"], name="fk_chat_actions_conversation"),
        sa.Index("ix_chat_actions_expiry", "expires_at"),
    )


class ModelConfigVersion(Base):
    __tablename__ = "model_config_versions"
    id: Mapped[object] = mapped_column(sa.Uuid, primary_key=True, default=uuid4)
    version: Mapped[int] = mapped_column(sa.Integer, nullable=False, unique=True)
    base_url: Mapped[str] = mapped_column(sa.String(500), nullable=False)
    model: Mapped[str] = mapped_column(sa.String(160), nullable=False)
    api_key_ciphertext: Mapped[str | None] = mapped_column(sa.Text)
    enabled: Mapped[bool] = mapped_column(sa.Boolean, nullable=False, default=False)
    thinking_mode: Mapped[str] = mapped_column(sa.String(32), nullable=False)
    capabilities: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default=sa.text("'{}'::jsonb"))
    diagnostic: Mapped[str | None] = mapped_column(sa.String(1000))
    created_by: Mapped[object] = mapped_column(sa.Uuid, nullable=False)
    created_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False, default=utcnow, server_default=sa.func.now())
    __table_args__ = (sa.CheckConstraint("version > 0", name="ck_model_config_versions_version"),)
