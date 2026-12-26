"""Additive upgrade from the original collaboration database."""

from alembic import op
import sqlalchemy as sa

revision = "v678"
down_revision = None


def upgrade():
    op.create_table(
        "allocation_previews",
        sa.Column("token", sa.String(64), primary_key=True),
        sa.Column("release_id", sa.Integer, nullable=False),
        sa.Column("expires", sa.BigInteger, nullable=False),
        sa.Column("digest", sa.String(64), nullable=False),
        sa.Column("payload", sa.Text, nullable=False),
    )
    op.create_table(
        "analysis_history",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("release_id", sa.Integer, nullable=False),
        sa.Column("caswid", sa.Text, nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("source", sa.Text, nullable=False),
        sa.Column("actor", sa.Text, nullable=False),
        sa.Column("payload", sa.Text, nullable=False),
        sa.Column("created_at", sa.DateTime, server_default=sa.func.now()),
    )
    op.create_index(
        "analysis_lookup", "analysis_history", ["fingerprint", "source", "id"]
    )
    op.create_index("analysis_case", "analysis_history", ["caswid", "id"])
    op.create_table(
        "analysis_jobs",
        sa.Column("release_id", sa.Integer, primary_key=True),
        sa.Column("payload", sa.Text, nullable=False),
    )


def downgrade():
    raise RuntimeError("Restore a verified backup to preserve review history")
