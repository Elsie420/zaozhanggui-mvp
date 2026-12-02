"""Persistent Xiaozao chat, actions and versioned model configuration."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0005_xiaoman_chat"
down_revision = "0004_media_creation"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("chat_conversations",
        sa.Column("id", sa.Uuid(), primary_key=True), sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False), sa.Column("owner_user_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(160), nullable=False, server_default="新对话"),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("row_version", sa.Integer(), nullable=False, server_default="1"),
        sa.ForeignKeyConstraint(["tenant_id", "store_id"], ["stores.tenant_id", "stores.id"], name="fk_chat_conversations_store"),
        sa.ForeignKeyConstraint(["owner_user_id"], ["users.id"], name="fk_chat_conversations_owner"),
        sa.UniqueConstraint("tenant_id", "store_id", "id", name="uq_chat_conversations_tenant_store_id"),
        sa.CheckConstraint("row_version > 0", name="ck_chat_conversations_version"))
    op.create_index("ix_chat_conversations_owner", "chat_conversations", ["tenant_id", "store_id", "owner_user_id", "updated_at"])
    op.create_table("chat_messages",
        sa.Column("id", sa.Uuid(), primary_key=True), sa.Column("conversation_id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False), sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False), sa.Column("role", sa.String(16), nullable=False),
        sa.Column("text", sa.String(4000), nullable=False), sa.Column("status", sa.String(16), nullable=False, server_default="succeeded"),
        sa.Column("execution_mode", sa.String(16)), sa.Column("fallback_reason", sa.String(500)),
        sa.Column("platform", sa.String(40), nullable=False), sa.Column("mode", sa.String(16), nullable=False),
        sa.Column("source_scope_id", sa.Uuid()), sa.Column("task_id", sa.Uuid()),
        sa.Column("cards", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("request_hash", sa.CHAR(64)), sa.Column("model_config_snapshot", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["tenant_id", "store_id", "conversation_id"], ["chat_conversations.tenant_id", "chat_conversations.store_id", "chat_conversations.id"], name="fk_chat_messages_conversation"),
        sa.ForeignKeyConstraint(["tenant_id", "store_id", "source_scope_id"], ["source_scopes.tenant_id", "source_scopes.store_id", "source_scopes.id"], name="fk_chat_messages_source"),
        sa.ForeignKeyConstraint(["tenant_id", "store_id", "task_id"], ["tasks.tenant_id", "tasks.store_id", "tasks.id"], name="fk_chat_messages_task"),
        sa.UniqueConstraint("conversation_id", "sequence", name="uq_chat_messages_sequence"),
        sa.CheckConstraint("role IN ('user','assistant')", name="ck_chat_messages_role"),
        sa.CheckConstraint("status IN ('queued','running','waiting','succeeded','partial','failed')", name="ck_chat_messages_status"),
        sa.CheckConstraint("mode IN ('MOCK','LIVE')", name="ck_chat_messages_mode"))
    op.create_index("ix_chat_messages_conversation", "chat_messages", ["conversation_id", "sequence"])
    op.create_table("chat_send_keys",
        sa.Column("id", sa.Uuid(), primary_key=True), sa.Column("conversation_id", sa.Uuid(), nullable=False),
        sa.Column("owner_user_id", sa.Uuid(), nullable=False), sa.Column("key_hash", sa.CHAR(64), nullable=False),
        sa.Column("request_hash", sa.CHAR(64), nullable=False), sa.Column("user_message_id", sa.Uuid(), nullable=False),
        sa.Column("assistant_message_id", sa.Uuid(), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["conversation_id"], ["chat_conversations.id"], name="fk_chat_send_keys_conversation"),
        sa.UniqueConstraint("conversation_id", "owner_user_id", "key_hash", name="uq_chat_send_key"))
    op.create_table("chat_actions",
        sa.Column("id", sa.Uuid(), primary_key=True), sa.Column("tenant_id", sa.Uuid(), nullable=False), sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("source_scope_id", sa.Uuid(), nullable=False), sa.Column("conversation_id", sa.Uuid(), nullable=False),
        sa.Column("owner_user_id", sa.Uuid(), nullable=False), sa.Column("action_type", sa.String(32), nullable=False),
        sa.Column("object_id", sa.Uuid(), nullable=False), sa.Column("object_version", sa.Integer(), nullable=False),
        sa.Column("summary_hash", sa.CHAR(64), nullable=False), sa.Column("payload", JSONB, nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False), sa.Column("consumed_at", sa.DateTime(timezone=True)),
        sa.ForeignKeyConstraint(["tenant_id", "store_id"], ["stores.tenant_id", "stores.id"], name="fk_chat_actions_store"),
        sa.ForeignKeyConstraint(["tenant_id", "store_id", "source_scope_id"], ["source_scopes.tenant_id", "source_scopes.store_id", "source_scopes.id"], name="fk_chat_actions_source"),
        sa.ForeignKeyConstraint(["conversation_id"], ["chat_conversations.id"], name="fk_chat_actions_conversation"))
    op.create_index("ix_chat_actions_expiry", "chat_actions", ["expires_at"])
    op.create_table("model_config_versions",
        sa.Column("id", sa.Uuid(), primary_key=True), sa.Column("version", sa.Integer(), nullable=False, unique=True),
        sa.Column("base_url", sa.String(500), nullable=False), sa.Column("model", sa.String(160), nullable=False),
        sa.Column("api_key_ciphertext", sa.Text()), sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("thinking_mode", sa.String(32), nullable=False), sa.Column("capabilities", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("diagnostic", sa.String(1000)), sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("version > 0", name="ck_model_config_versions_version"))
    op.drop_constraint("ck_tasks_task_type", "tasks", type_="check")
    op.create_check_constraint("ck_tasks_task_type", "tasks", '"task_type" IN (\'legacy_echo\', \'check_connection\', \'sync_store\', \'build_daily_report\', \'propose_package\', \'agent_turn\')')
    op.drop_constraint("ck_tasks_trigger", "tasks", type_="check")
    op.create_check_constraint("ck_tasks_trigger", "tasks", '"trigger" IN (\'manual\', \'schedule\', \'mode_switch\', \'backfill\', \'legacy\', \'agent\')')


def downgrade():
    op.drop_constraint("ck_tasks_trigger", "tasks", type_="check")
    op.create_check_constraint("ck_tasks_trigger", "tasks", '"trigger" IN (\'manual\', \'schedule\', \'mode_switch\', \'backfill\', \'legacy\')')
    op.drop_constraint("ck_tasks_task_type", "tasks", type_="check")
    op.create_check_constraint("ck_tasks_task_type", "tasks", '"task_type" IN (\'legacy_echo\', \'check_connection\', \'sync_store\', \'build_daily_report\', \'propose_package\')')
    op.drop_table("model_config_versions")
    op.drop_index("ix_chat_actions_expiry", table_name="chat_actions")
    op.drop_table("chat_actions")
    op.drop_table("chat_send_keys")
    op.drop_index("ix_chat_messages_conversation", table_name="chat_messages")
    op.drop_table("chat_messages")
    op.drop_index("ix_chat_conversations_owner", table_name="chat_conversations")
    op.drop_table("chat_conversations")
