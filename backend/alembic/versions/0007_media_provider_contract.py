"""Use the verified OpenAI Next image and Hailuo video contracts."""
from alembic import op


revision = "0007_media_provider_contract"
down_revision = "0006_media_model_config"
branch_labels = None
depends_on = None


def upgrade():
    # Preserve credentials, endpoint and any administrator-selected model names.
    op.execute("""
        UPDATE media_model_config SET image_model = 'gpt-image-2'
        WHERE image_model = 'grok-imagine-image-2.0'
    """)
    op.execute("""
        UPDATE media_model_config SET video_model = 'MiniMax-H3'
        WHERE video_model = 'grok-imagine-video-1.5'
    """)
    op.alter_column("media_model_config", "image_model", server_default="gpt-image-2")
    op.alter_column("media_model_config", "video_model", server_default="MiniMax-H3")


def downgrade():
    # Revert only database defaults; leave saved administrator choices intact.
    op.alter_column("media_model_config", "image_model", server_default="grok-imagine-image-2.0")
    op.alter_column("media_model_config", "video_model", server_default="grok-imagine-video-1.5")
