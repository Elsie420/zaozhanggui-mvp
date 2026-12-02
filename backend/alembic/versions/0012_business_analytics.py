"""Store-scoped daily business metrics and reviewed import receipts."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0012_business_analytics"
down_revision = "0011_package_costing"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("analytics_daily",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("tenant_id", sa.Uuid, nullable=False),
        sa.Column("store_id", sa.Uuid, nullable=False),
        sa.Column("outlet", sa.String(60), nullable=False),
        sa.Column("industry", sa.String(32), nullable=False),
        sa.Column("platform", sa.String(40), nullable=False),
        sa.Column("business_date", sa.Date, nullable=False),
        sa.Column("data", JSONB, nullable=False),
        sa.Column("content_hash", sa.CHAR(64), nullable=False),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("updated_by", sa.Uuid, nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["tenant_id", "store_id"], ["stores.tenant_id", "stores.id"], name="fk_analytics_daily_store"),
        sa.ForeignKeyConstraint(["tenant_id", "store_id", "updated_by"],
            ["memberships.tenant_id", "memberships.store_id", "memberships.user_id"], name="fk_analytics_daily_actor"),
        sa.UniqueConstraint("tenant_id", "store_id", "outlet", "platform", "business_date", name="uq_analytics_daily_key"),
        sa.CheckConstraint("version > 0", name="ck_analytics_daily_version"),
        sa.CheckConstraint("content_hash ~ '^[0-9a-f]{64}$'", name="ck_analytics_daily_hash"),
        sa.CheckConstraint("jsonb_typeof(data) = 'object'", name="ck_analytics_daily_data"))
    op.create_index("ix_analytics_daily_scope_date", "analytics_daily", ["tenant_id", "store_id", "business_date"])
    op.create_table("analytics_imports",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("tenant_id", sa.Uuid, nullable=False),
        sa.Column("store_id", sa.Uuid, nullable=False),
        sa.Column("preview_hash", sa.CHAR(64), nullable=False),
        sa.Column("payload_hash", sa.CHAR(64), nullable=False),
        sa.Column("result", JSONB, nullable=False),
        sa.Column("imported_by", sa.Uuid, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["tenant_id", "store_id"], ["stores.tenant_id", "stores.id"], name="fk_analytics_import_store"),
        sa.ForeignKeyConstraint(["tenant_id", "store_id", "imported_by"],
            ["memberships.tenant_id", "memberships.store_id", "memberships.user_id"], name="fk_analytics_import_actor"),
        sa.UniqueConstraint("tenant_id", "store_id", "preview_hash", name="uq_analytics_import_preview"))


def downgrade():
    op.drop_table("analytics_imports")
    op.drop_index("ix_analytics_daily_scope_date", table_name="analytics_daily")
    op.drop_table("analytics_daily")
