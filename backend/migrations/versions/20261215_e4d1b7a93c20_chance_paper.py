"""chance paper account and switch

Revision ID: e4d1b7a93c20
Revises: c2a8e1f07b3d
Create Date: 2026-12-15 13:00:00.000000+00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e4d1b7a93c20"
down_revision: str | Sequence[str] | None = "c2a8e1f07b3d"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "chance_paper_account",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("started_on", sa.Date(), nullable=False),
        sa.Column("capital", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_chance_paper_account")),
    )
    op.create_table(
        "chance_paper_switch",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_chance_paper_switch")),
    )
    op.create_index(
        op.f("ix_chance_paper_switch_day"), "chance_paper_switch", ["day"], unique=False
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f("ix_chance_paper_switch_day"), table_name="chance_paper_switch")
    op.drop_table("chance_paper_switch")
    op.drop_table("chance_paper_account")
