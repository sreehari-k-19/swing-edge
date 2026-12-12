"""fundamentals snapshots

Revision ID: a42758c99688
Revises: a645a8ac087f
Create Date: 2026-12-12 05:46:01.220996+00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a42758c99688"
down_revision: str | Sequence[str] | None = "a645a8ac087f"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Rebuild fundamentals (empty so far) as dated snapshots."""
    op.drop_table("fundamentals")
    op.create_table(
        "fundamentals",
        sa.Column("symbol", sa.String(length=32), nullable=False),
        sa.Column("as_of", sa.Date(), nullable=False),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("roe_pct", sa.Float(), nullable=True),
        sa.Column("debt_to_equity", sa.Float(), nullable=True),
        sa.Column("sales_growth_pct", sa.Float(), nullable=True),
        sa.Column("profit_growth_pct", sa.Float(), nullable=True),
        sa.Column("promoter_pledge_pct", sa.Float(), nullable=True),
        sa.Column("sector", sa.String(length=100), nullable=True),
        sa.Column("industry", sa.String(length=100), nullable=True),
        sa.PrimaryKeyConstraint("symbol", "as_of", "source", name="pk_fundamentals"),
    )


def downgrade() -> None:
    """Back to the initial quarterly shape."""
    op.drop_table("fundamentals")
    op.create_table(
        "fundamentals",
        sa.Column("symbol", sa.String(length=32), nullable=False),
        sa.Column("period_end", sa.Date(), nullable=False),
        sa.Column("known_from", sa.Date(), nullable=False),
        sa.Column("sales", sa.Float(), nullable=True),
        sa.Column("net_profit", sa.Float(), nullable=True),
        sa.Column("debt_to_equity", sa.Float(), nullable=True),
        sa.Column("roe_pct", sa.Float(), nullable=True),
        sa.Column("promoter_pledge_pct", sa.Float(), nullable=True),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.PrimaryKeyConstraint("symbol", "period_end"),
    )
    op.create_index("ix_fundamentals_known_from", "fundamentals", ["known_from"])
