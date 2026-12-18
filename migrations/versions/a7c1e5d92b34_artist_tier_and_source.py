"""artist tier, origin country and source

Revision ID: a7c1e5d92b34
Revises: 88dbce6df158
"""
from alembic import op
import sqlalchemy as sa

revision = "a7c1e5d92b34"
down_revision = "88dbce6df158"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "artists",
        sa.Column("tier", sa.String(length=12), server_default="emerging", nullable=False),
    )
    op.add_column("artists", sa.Column("origin_country", sa.String(length=2), nullable=True))
    op.add_column("artists", sa.Column("source", sa.String(length=30), nullable=True))
    op.create_index("ix_artists_tier", "artists", ["tier"])
    op.create_check_constraint(
        "ck_artists_tier", "artists", "tier IN ('established', 'rising', 'emerging')"
    )


def downgrade():
    op.drop_constraint("ck_artists_tier", "artists", type_="check")
    op.drop_index("ix_artists_tier", table_name="artists")
    op.drop_column("artists", "source")
    op.drop_column("artists", "origin_country")
    op.drop_column("artists", "tier")