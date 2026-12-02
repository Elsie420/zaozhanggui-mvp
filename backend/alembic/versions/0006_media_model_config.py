"""Admin-managed media enable switch and separate image/video model settings."""
from alembic import op
import sqlalchemy as sa

revision = "0006_media_model_config"
down_revision = "0005_xiaoman_chat"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "media_model_config",
        sa.Column("id", sa.SmallInteger(), primary_key=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("base_url", sa.String(500), nullable=False, server_default="https://api.openai-next.com/v1"),
        sa.Column("image_model", sa.String(160), nullable=False, server_default="grok-imagine-image-2.0"),
        sa.Column("video_model", sa.String(160), nullable=False, server_default="grok-imagine-video-1.5"),
        sa.Column("api_key_ciphertext", sa.Text()),
        sa.Column("updated_by", sa.Uuid()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("id = 1", name="ck_media_model_config_singleton"),
        sa.CheckConstraint("version > 0", name="ck_media_model_config_version"),
        sa.CheckConstraint("NOT enabled OR api_key_ciphertext IS NOT NULL", name="ck_media_model_config_enabled_key"),
        sa.ForeignKeyConstraint(["updated_by"], ["users.id"], name="fk_media_model_config_admin"),
    )


def downgrade():
    op.drop_table("media_model_config")
