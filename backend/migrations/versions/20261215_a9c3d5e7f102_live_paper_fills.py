"""live paper fills

Revision ID: a9c3d5e7f102
Revises: f7b2c91d4a05
Create Date: 2026-12-15 22:00:00.000000+00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a9c3d5e7f102"
down_revision: str | Sequence[str] | None = "f7b2c91d4a05"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "live_paper_fills",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("lane", sa.String(length=24), nullable=False),
        sa.Column("ref", sa.Date(), nullable=False),
        sa.Column("symbol", sa.String(length=32), nullable=False),
        sa.Column("side", sa.String(length=4), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("price", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("costs", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("reason", sa.String(length=8), nullable=False),
        sa.Column("stop_price", sa.Numeric(precision=14, scale=2), nullable=True),
        sa.Column("hold_months", sa.Integer(), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_live_paper_fills")),
        sa.UniqueConstraint("lane", "ref", "symbol", "side", name=op.f("uq_live_paper_fills_lane")),
    )
    op.create_index(op.f("ix_live_paper_fills_at"), "live_paper_fills", ["at"], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f("ix_live_paper_fills_at"), table_name="live_paper_fills")
    op.drop_table("live_paper_fills")
