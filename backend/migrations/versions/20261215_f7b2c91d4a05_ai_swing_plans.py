"""ai swing plans

Revision ID: f7b2c91d4a05
Revises: e4d1b7a93c20
Create Date: 2026-12-15 20:00:00.000000+00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f7b2c91d4a05"
down_revision: str | Sequence[str] | None = "e4d1b7a93c20"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "ai_swing_plans",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("as_of", sa.Date(), nullable=False),
        sa.Column("regime", sa.String(length=16), nullable=True),
        sa.Column("model", sa.String(length=64), nullable=False),
        sa.Column("prompt_hash", sa.String(length=32), nullable=False),
        sa.Column("lines", sa.JSON(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ai_swing_plans")),
        sa.UniqueConstraint("as_of", name=op.f("uq_ai_swing_plans_as_of")),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("ai_swing_plans")
