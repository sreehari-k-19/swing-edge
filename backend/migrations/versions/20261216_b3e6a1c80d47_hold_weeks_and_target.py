"""hold in weeks and a profit target on live paper fills (ADR 0016)

Revision ID: b3e6a1c80d47
Revises: a9c3d5e7f102
Create Date: 2026-12-16 04:30:00.000000+00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b3e6a1c80d47"
down_revision: str | Sequence[str] | None = "a9c3d5e7f102"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    # Old values were months (1-3); the table was empty when this ran (no live fill yet).
    op.execute("ALTER TABLE live_paper_fills RENAME COLUMN hold_months TO hold_weeks")
    op.add_column(
        "live_paper_fills",
        sa.Column("target_price", sa.Numeric(precision=14, scale=2), nullable=True),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("live_paper_fills", "target_price")
    op.execute("ALTER TABLE live_paper_fills RENAME COLUMN hold_weeks TO hold_months")
