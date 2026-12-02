"""Store-owned model credentials, independent of platform model defaults."""
from alembic import op
import sqlalchemy as sa

revision = "0008_merchant_ai"
down_revision = "0007_media_provider_contract"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("merchant_model_profiles",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("tenant_id", sa.Uuid, nullable=False),
        sa.Column("store_id", sa.Uuid, nullable=False),
        sa.Column("capability", sa.String(24), nullable=False),
        sa.Column("backend", sa.String(24), nullable=False),
        sa.Column("enabled", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("base_url", sa.String(500), nullable=False),
        sa.Column("model", sa.String(160), nullable=False),
        sa.Column("api_key_ciphertext", sa.Text),
        sa.Column("version", sa.Integer, nullable=False, server_default="1"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["tenant_id", "store_id"], ["stores.tenant_id", "stores.id"], name="fk_merchant_model_store"),
        sa.UniqueConstraint("tenant_id", "store_id", "capability", name="uq_merchant_model_capability"),
        sa.CheckConstraint("capability IN ('vision','asr','planner','customer_service')", name="ck_merchant_model_capability"),
        sa.CheckConstraint("backend IN ('compatible','local_vision','local_whisper')", name="ck_merchant_model_backend"),
        sa.CheckConstraint("version > 0", name="ck_merchant_model_version"),
    )


def downgrade():
    op.drop_table("merchant_model_profiles")
