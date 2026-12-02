"""Store-scoped customer service conversations, memory and reply reservations."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB


revision = "0009_customer_service"
down_revision = "0008_merchant_ai"
branch_labels = None
depends_on = None


def scoped_columns():
    return [sa.Column("id", sa.Uuid(), primary_key=True), sa.Column("tenant_id", sa.Uuid(), nullable=False),
            sa.Column("store_id", sa.Uuid(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())]


def upgrade():
    op.create_table("customer_conversations", *scoped_columns(),
        sa.Column("platform", sa.String(24), nullable=False), sa.Column("account_id", sa.String(128), nullable=False),
        sa.Column("customer_id", sa.String(128), nullable=False), sa.Column("customer_name", sa.String(80), nullable=False),
        sa.Column("memory", sa.String(2000), nullable=False, server_default=""),
        sa.Column("auto_reply", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("next_sequence", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["tenant_id", "store_id"], ["stores.tenant_id", "stores.id"], name="fk_customer_conversations_store"),
        sa.UniqueConstraint("tenant_id", "store_id", "id", name="uq_customer_conversations_scope"),
        sa.UniqueConstraint("tenant_id", "store_id", "platform", "account_id", "customer_id", name="uq_customer_conversations_customer"),
        sa.CheckConstraint("platform IN ('douyin','meituan','taobao-shangou')", name="ck_customer_conversations_platform"),
        sa.CheckConstraint("revision > 0 AND next_sequence > 0", name="ck_customer_conversations_revision"))
    op.create_index("ix_customer_conversations_store", "customer_conversations", ["tenant_id", "store_id", "updated_at"])
    op.create_table("customer_messages", *scoped_columns(),
        sa.Column("conversation_id", sa.Uuid(), nullable=False), sa.Column("external_id", sa.String(200), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False), sa.Column("role", sa.String(24), nullable=False),
        sa.Column("text", sa.String(4000), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id", "store_id", "conversation_id"], ["customer_conversations.tenant_id", "customer_conversations.store_id", "customer_conversations.id"], ondelete="CASCADE", name="fk_customer_messages_conversation"),
        sa.UniqueConstraint("tenant_id", "store_id", "conversation_id", "id", name="uq_customer_messages_scope"),
        sa.UniqueConstraint("conversation_id", "sequence", name="uq_customer_messages_sequence"),
        sa.UniqueConstraint("tenant_id", "store_id", "conversation_id", "external_id", name="uq_customer_messages_event"),
        sa.CheckConstraint("role IN ('customer','staff','assistant','handoff_rule')", name="ck_customer_messages_role"))
    op.create_index("ix_customer_messages_conversation", "customer_messages", ["conversation_id", "sequence"])
    op.create_table("customer_settings", *scoped_columns(),
        sa.Column("data", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
        sa.ForeignKeyConstraint(["tenant_id", "store_id"], ["stores.tenant_id", "stores.id"], name="fk_customer_settings_store"),
        sa.UniqueConstraint("tenant_id", "store_id", name="uq_customer_settings_store"),
        sa.CheckConstraint("revision > 0 AND jsonb_typeof(data)='object'", name="ck_customer_settings_data"))
    op.create_table("customer_reply_jobs", *scoped_columns(),
        sa.Column("conversation_id", sa.Uuid(), nullable=False), sa.Column("message_id", sa.Uuid(), nullable=False),
        sa.Column("token", sa.Uuid(), nullable=False), sa.Column("state", sa.String(16), nullable=False),
        sa.Column("conversation_revision", sa.Integer(), nullable=False), sa.Column("settings_revision", sa.Integer(), nullable=False),
        sa.Column("model_snapshot", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["tenant_id", "store_id", "conversation_id"], ["customer_conversations.tenant_id", "customer_conversations.store_id", "customer_conversations.id"], ondelete="CASCADE", name="fk_customer_reply_jobs_conversation"),
        sa.ForeignKeyConstraint(["tenant_id", "store_id", "conversation_id", "message_id"], ["customer_messages.tenant_id", "customer_messages.store_id", "customer_messages.conversation_id", "customer_messages.id"], ondelete="CASCADE", name="fk_customer_reply_jobs_message"),
        sa.UniqueConstraint("conversation_id", "message_id", name="uq_customer_reply_jobs_message"),
        sa.CheckConstraint("state IN ('processing','done','failed','discarded','unknown')", name="ck_customer_reply_jobs_state"))


def downgrade():
    op.drop_table("customer_reply_jobs")
    op.drop_table("customer_settings")
    op.drop_index("ix_customer_messages_conversation", table_name="customer_messages")
    op.drop_table("customer_messages")
    op.drop_index("ix_customer_conversations_store", table_name="customer_conversations")
    op.drop_table("customer_conversations")
