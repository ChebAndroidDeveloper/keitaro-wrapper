from alembic import op
import sqlalchemy as sa

revision = "0001"
down_revision = None


def upgrade():
    op.create_table(
        "editor_streams",
        sa.Column("stream_id", sa.Integer(), primary_key=True),
        sa.Column("campaign_id", sa.Integer(), nullable=False, index=True),
        sa.Column("published", sa.JSON(), nullable=False),
        sa.Column("draft", sa.JSON(), nullable=False),
        sa.Column("remote_signature", sa.JSON(), nullable=False),
    )
    op.create_table(
        "demo_tracker",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("data", sa.JSON(), nullable=False),
    )


def downgrade():
    op.drop_table("demo_tracker")
    op.drop_table("editor_streams")
