"""Independent store costing sheets, frozen versions and merchant confirmations."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB


revision = "0011_package_costing"
down_revision = "0010_reference_editing"
branch_labels = None
depends_on = None


def scoped_columns():
    return [sa.Column("id", sa.Uuid, primary_key=True),
            sa.Column("tenant_id", sa.Uuid, nullable=False),
            sa.Column("store_id", sa.Uuid, nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())]


def upgrade():
    op.create_table("cost_worksheets", *scoped_columns(),
        sa.Column("current_version", sa.BigInteger, nullable=False),
        sa.Column("current_content_hash", sa.CHAR(64), nullable=False),
        sa.Column("current_confirmation_id", sa.Uuid),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["tenant_id", "store_id"], ["stores.tenant_id", "stores.id"],
                                name="fk_costing_worksheets_store"),
        sa.UniqueConstraint("tenant_id", "store_id", "id", name="uq_costing_worksheets_scope"),
        sa.CheckConstraint("current_version > 0", name="ck_costing_worksheets_version"),
        sa.CheckConstraint("current_content_hash ~ '^[0-9a-f]{64}$'", name="ck_costing_worksheets_hash"))
    op.create_index("ix_costing_worksheets_store_updated", "cost_worksheets", ["tenant_id", "store_id", "updated_at"])
    op.create_table("cost_worksheet_versions", *scoped_columns(),
        sa.Column("worksheet_id", sa.Uuid, nullable=False),
        sa.Column("version", sa.BigInteger, nullable=False),
        sa.Column("schema_version", sa.String(32), nullable=False),
        sa.Column("rule_version", sa.String(64), nullable=False),
        sa.Column("content_hash", sa.CHAR(64), nullable=False),
        sa.Column("data", JSONB, nullable=False),
        sa.Column("calculation", JSONB, nullable=False),
        sa.Column("created_by", sa.Uuid, nullable=False),
        sa.ForeignKeyConstraint(["tenant_id", "store_id", "worksheet_id"],
                                ["cost_worksheets.tenant_id", "cost_worksheets.store_id", "cost_worksheets.id"],
                                name="fk_costing_versions_worksheet"),
        sa.ForeignKeyConstraint(["tenant_id", "store_id", "created_by"],
                                ["memberships.tenant_id", "memberships.store_id", "memberships.user_id"],
                                name="fk_costing_versions_creator"),
        sa.UniqueConstraint("tenant_id", "store_id", "worksheet_id", "version", name="uq_costing_versions_number"),
        sa.UniqueConstraint("tenant_id", "store_id", "worksheet_id", "version", "content_hash", name="uq_costing_versions_hash"),
        sa.CheckConstraint("version > 0", name="ck_costing_versions_version"),
        sa.CheckConstraint("content_hash ~ '^[0-9a-f]{64}$'", name="ck_costing_versions_hash"),
        sa.CheckConstraint("jsonb_typeof(data) = 'object' AND jsonb_typeof(calculation) = 'object'",
                           name="ck_costing_versions_data"))
    op.create_table("cost_worksheet_confirmations", *scoped_columns(),
        sa.Column("worksheet_id", sa.Uuid, nullable=False),
        sa.Column("version", sa.BigInteger, nullable=False),
        sa.Column("content_hash", sa.CHAR(64), nullable=False),
        sa.Column("confirmed_by", sa.Uuid, nullable=False),
        sa.ForeignKeyConstraint(["tenant_id", "store_id", "worksheet_id", "version", "content_hash"],
                                ["cost_worksheet_versions.tenant_id", "cost_worksheet_versions.store_id",
                                 "cost_worksheet_versions.worksheet_id", "cost_worksheet_versions.version",
                                 "cost_worksheet_versions.content_hash"], name="fk_costing_confirmations_version"),
        sa.ForeignKeyConstraint(["tenant_id", "store_id", "confirmed_by"],
                                ["memberships.tenant_id", "memberships.store_id", "memberships.user_id"],
                                name="fk_costing_confirmations_actor"),
        sa.UniqueConstraint("tenant_id", "store_id", "worksheet_id", "version", name="uq_costing_confirmations_version"),
        sa.UniqueConstraint("tenant_id", "store_id", "worksheet_id", "version", "content_hash", "id",
                            name="uq_costing_confirmations_pointer"),
        sa.CheckConstraint("version > 0", name="ck_costing_confirmations_version"),
        sa.CheckConstraint("content_hash ~ '^[0-9a-f]{64}$'", name="ck_costing_confirmations_hash"))
    op.create_foreign_key("fk_costing_worksheets_current_version", "cost_worksheets", "cost_worksheet_versions",
        ["tenant_id", "store_id", "id", "current_version", "current_content_hash"],
        ["tenant_id", "store_id", "worksheet_id", "version", "content_hash"],
        deferrable=True, initially="DEFERRED")
    op.create_foreign_key("fk_costing_worksheets_current_confirmation", "cost_worksheets", "cost_worksheet_confirmations",
        ["tenant_id", "store_id", "id", "current_version", "current_content_hash", "current_confirmation_id"],
        ["tenant_id", "store_id", "worksheet_id", "version", "content_hash", "id"],
        deferrable=True, initially="DEFERRED")
    op.execute("""CREATE FUNCTION zzg_costing_immutable() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          RAISE EXCEPTION '% is immutable; create a new version', TG_TABLE_NAME USING ERRCODE='23514';
        END $$""")
    for table in ("cost_worksheet_versions", "cost_worksheet_confirmations"):
        op.execute(f"CREATE TRIGGER tr_{table}_immutable BEFORE UPDATE OR DELETE ON {table} "
                   "FOR EACH ROW EXECUTE FUNCTION zzg_costing_immutable()")
    op.execute("""CREATE FUNCTION zzg_costing_confirm_current() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF NOT EXISTS (SELECT 1 FROM cost_worksheets w WHERE w.tenant_id=NEW.tenant_id
              AND w.store_id=NEW.store_id AND w.id=NEW.worksheet_id
              AND w.current_version=NEW.version AND w.current_content_hash=NEW.content_hash) THEN
            RAISE EXCEPTION 'only the current costing version can be confirmed' USING ERRCODE='23514';
          END IF;
          RETURN NEW;
        END $$""")
    op.execute("CREATE TRIGGER tr_costing_confirm_current BEFORE INSERT ON cost_worksheet_confirmations "
               "FOR EACH ROW EXECUTE FUNCTION zzg_costing_confirm_current()")


def downgrade():
    op.drop_constraint("fk_costing_worksheets_current_confirmation", "cost_worksheets", type_="foreignkey")
    op.drop_constraint("fk_costing_worksheets_current_version", "cost_worksheets", type_="foreignkey")
    op.drop_table("cost_worksheet_confirmations")
    op.drop_table("cost_worksheet_versions")
    op.drop_index("ix_costing_worksheets_store_updated", table_name="cost_worksheets")
    op.drop_table("cost_worksheets")
    op.execute("DROP FUNCTION zzg_costing_confirm_current()")
    op.execute("DROP FUNCTION zzg_costing_immutable()")
