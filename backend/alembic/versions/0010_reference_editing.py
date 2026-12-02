"""Reference editing plans and store preferences."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0010_reference_editing"
down_revision = "0009_customer_service"
branch_labels = None
depends_on = None


def upgrade():
    op.drop_constraint("ck_media_model_config_enabled_key", "media_model_config", type_="check")
    op.add_column("media_works", sa.Column("editing", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")))
    op.create_table("media_preferences",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("tenant_id", sa.Uuid, nullable=False),
        sa.Column("store_id", sa.Uuid, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("version", sa.Integer, nullable=False, server_default="1"),
        sa.Column("preferences", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("notes", sa.Text, nullable=False, server_default=""),
        sa.ForeignKeyConstraint(["tenant_id", "store_id"], ["stores.tenant_id", "stores.id"], ondelete="CASCADE", name="fk_media_preferences_store"),
        sa.UniqueConstraint("tenant_id", "store_id", name="uq_media_preferences_store"),
        sa.CheckConstraint("version > 0 AND jsonb_typeof(preferences)='object'", name="ck_media_preferences_valid"))


def downgrade():
    op.execute("UPDATE media_model_config SET enabled = false WHERE api_key_ciphertext IS NULL")
    op.create_check_constraint("ck_media_model_config_enabled_key", "media_model_config",
                               "NOT enabled OR api_key_ciphertext IS NOT NULL")
    op.drop_table("media_preferences")
    op.drop_column("media_works", "editing")
