"""Add mock platform scopes and schedule each connection independently.

Revision ID: 0003_multiplatform
Revises: 0002_mvp_schema
"""
from alembic import op
import sqlalchemy as sa

revision = "0003_multiplatform"
down_revision = "0002_mvp_schema"
branch_labels = None
depends_on = None

PLATFORMS = "platform IN ('DOUYIN_LIFE','MEITUAN_CATERING','TAOBAO_SHANGOU_INSTORE')"


def upgrade():
    for table in ("platform_connections", "source_scopes"):
        op.drop_constraint(f"ck_{table}_platform", table, type_="check")
        op.create_check_constraint(f"ck_{table}_platform", table, PLATFORMS)
    op.create_unique_constraint("uq_platform_connections_platform_id", "platform_connections",
        ["tenant_id", "store_id", "platform", "id"])
    op.create_foreign_key("fk_source_scopes_connection_platform", "source_scopes", "platform_connections",
        ["tenant_id", "store_id", "platform", "connection_id"], ["tenant_id", "store_id", "platform", "id"],
        ondelete="RESTRICT")
    op.create_check_constraint("ck_source_scopes_platform_environment", "source_scopes",
        "platform='DOUYIN_LIFE' OR provider_environment='LOCAL_MOCK'")

    op.add_column("schedule_runs", sa.Column("connection_id", sa.Uuid(), nullable=True))
    op.execute("UPDATE schedule_runs AS run SET connection_id=source.connection_id FROM source_scopes AS source "
        "WHERE source.tenant_id=run.tenant_id AND source.store_id=run.store_id AND source.id=run.source_scope_id")
    op.alter_column("schedule_runs", "connection_id", nullable=False)
    op.create_foreign_key("fk_schedule_runs_connection_id_t", "schedule_runs", "platform_connections",
        ["tenant_id", "store_id", "connection_id"], ["tenant_id", "store_id", "id"], ondelete="RESTRICT")
    op.create_foreign_key("fk_schedule_runs_source_connection", "schedule_runs", "source_scopes",
        ["tenant_id", "store_id", "connection_id", "source_scope_id"],
        ["tenant_id", "store_id", "connection_id", "id"], ondelete="RESTRICT")
    op.drop_constraint("uq_schedule_runs_store_date_type", "schedule_runs", type_="unique")
    op.create_unique_constraint("uq_schedule_runs_connection_date_type", "schedule_runs",
        ["tenant_id", "store_id", "connection_id", "business_date", "schedule_type"])


def downgrade():
    # Refuse an unrepresentable downgrade; never delete another platform's data.
    op.execute("""DO $$ BEGIN
      IF EXISTS (SELECT 1 FROM platform_connections WHERE platform<>'DOUYIN_LIFE') THEN
        RAISE EXCEPTION 'Cannot downgrade while non-Douyin platform connections exist';
      END IF;
      IF EXISTS (SELECT 1 FROM schedule_runs GROUP BY tenant_id,store_id,business_date,schedule_type HAVING count(*)>1) THEN
        RAISE EXCEPTION 'Cannot downgrade connection-scoped schedule history';
      END IF;
    END $$""")
    op.drop_constraint("uq_schedule_runs_connection_date_type", "schedule_runs", type_="unique")
    op.create_unique_constraint("uq_schedule_runs_store_date_type", "schedule_runs",
        ["tenant_id", "store_id", "business_date", "schedule_type"])
    op.drop_constraint("fk_schedule_runs_source_connection", "schedule_runs", type_="foreignkey")
    op.drop_constraint("fk_schedule_runs_connection_id_t", "schedule_runs", type_="foreignkey")
    op.drop_column("schedule_runs", "connection_id")
    op.drop_constraint("ck_source_scopes_platform_environment", "source_scopes", type_="check")
    op.drop_constraint("fk_source_scopes_connection_platform", "source_scopes", type_="foreignkey")
    op.drop_constraint("uq_platform_connections_platform_id", "platform_connections", type_="unique")
    for table in ("source_scopes", "platform_connections"):
        op.drop_constraint(f"ck_{table}_platform", table, type_="check")
        op.create_check_constraint(f"ck_{table}_platform", table, "platform='DOUYIN_LIFE'")
