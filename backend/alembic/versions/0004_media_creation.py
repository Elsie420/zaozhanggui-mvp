"""Independent store-scoped media works, assets and paid-call ledger (frozen DDL)."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0004_media_creation"
down_revision = "0003_multiplatform"
branch_labels = None
depends_on = None


def scope():
    return [sa.Column("id", sa.Uuid(), primary_key=True), sa.Column("tenant_id", sa.Uuid(), nullable=False),
            sa.Column("store_id", sa.Uuid(), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())]


def upgrade():
    op.create_table("media_works", *scope(),
        sa.Column("kind", sa.String(16), nullable=False), sa.Column("status", sa.String(16), nullable=False, server_default="queued"),
        sa.Column("title", sa.String(40), nullable=False), sa.Column("selling_points", sa.String(150), nullable=False, server_default=""),
        sa.Column("price_text", sa.String(30), nullable=False, server_default=""), sa.Column("assets", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("allow_ai", sa.Boolean(), nullable=False), sa.Column("package_id", sa.Uuid(), nullable=True),
        sa.Column("progress", sa.Integer(), nullable=False, server_default="0"), sa.Column("error", sa.String(500)),
        sa.Column("outputs", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")), sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["tenant_id", "store_id"], ["stores.tenant_id", "stores.id"], ondelete="RESTRICT", name="fk_media_works_store"),
        sa.UniqueConstraint("tenant_id", "store_id", "id", name="uq_media_works_scope"),
        sa.CheckConstraint("kind IN ('image','video')", name="ck_media_works_kind"),
        sa.CheckConstraint("status IN ('queued','running','succeeded','failed','unknown')", name="ck_media_works_status"),
        sa.CheckConstraint("progress BETWEEN 0 AND 100 AND revision > 0", name="ck_media_works_progress"),
        sa.CheckConstraint("jsonb_typeof(assets)='array' AND jsonb_typeof(outputs)='object'", name="ck_media_works_json"))
    op.create_index("ix_media_works_queue", "media_works", ["status", "created_at"])
    op.create_index("ix_media_works_store_created", "media_works", ["tenant_id", "store_id", "created_at"])
    op.create_table("media_assets", *scope(), sa.Column("work_id", sa.Uuid()), sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("filename", sa.String(160), nullable=False), sa.Column("storage_key", sa.String(80), nullable=False, unique=True),
        sa.Column("content_type", sa.String(40), nullable=False), sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256", sa.CHAR(64), nullable=False), sa.Column("role", sa.String(24), nullable=False, server_default="upload"),
        sa.ForeignKeyConstraint(["tenant_id", "store_id"], ["stores.tenant_id", "stores.id"], ondelete="RESTRICT", name="fk_media_assets_store"),
        sa.ForeignKeyConstraint(["tenant_id", "store_id", "work_id"], ["media_works.tenant_id", "media_works.store_id", "media_works.id"], ondelete="RESTRICT", name="fk_media_assets_work"),
        sa.UniqueConstraint("tenant_id", "store_id", "id", name="uq_media_assets_scope"),
        sa.CheckConstraint("kind IN ('image','video') AND size_bytes BETWEEN 1 AND 52428800", name="ck_media_assets_kind_size"),
        sa.CheckConstraint("role IN ('upload','background','shot','output','cover')", name="ck_media_assets_role"))
    op.create_table("media_steps", *scope(), sa.Column("work_id", sa.Uuid(), nullable=False), sa.Column("step_key", sa.String(24), nullable=False),
        sa.Column("status", sa.String(16), nullable=False), sa.Column("budget_date", sa.Date(), nullable=False), sa.Column("provider_request_id", sa.String(200)),
        sa.Column("result", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")), sa.Column("asset_id", sa.Uuid()),
        sa.ForeignKeyConstraint(["tenant_id", "store_id", "work_id"], ["media_works.tenant_id", "media_works.store_id", "media_works.id"], ondelete="RESTRICT", name="fk_media_steps_work"),
        sa.ForeignKeyConstraint(["tenant_id", "store_id", "asset_id"], ["media_assets.tenant_id", "media_assets.store_id", "media_assets.id"], ondelete="RESTRICT", name="fk_media_steps_asset"),
        sa.UniqueConstraint("work_id", "step_key", name="uq_media_steps_work_key"),
        sa.CheckConstraint("step_key IN ('image_background','video_shot')", name="ck_media_steps_key"),
        sa.CheckConstraint("status IN ('submitting','polling','received','succeeded','failed','unknown')", name="ck_media_steps_status"))
    op.create_index("ix_media_steps_budget", "media_steps", ["tenant_id", "store_id", "budget_date"])


def downgrade():
    op.drop_table("media_steps")
    op.drop_table("media_assets")
    op.drop_table("media_works")
