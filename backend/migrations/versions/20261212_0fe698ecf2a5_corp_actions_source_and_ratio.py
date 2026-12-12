"""corp actions source and ratio

Revision ID: 0fe698ecf2a5
Revises: 856c2d983da2
Create Date: 2026-12-12 05:00:17.307809+00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0fe698ecf2a5"
down_revision: str | Sequence[str] | None = "856c2d983da2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Rebuild corp_actions (empty so far): add source, require ratio, one action per day."""
    op.drop_table("corp_actions")
    op.create_table(
        "corp_actions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("symbol", sa.String(length=32), nullable=False),
        sa.Column("ex_date", sa.Date(), nullable=False),
        sa.Column("action_type", sa.String(length=16), nullable=False),
        sa.Column("ratio", sa.Float(), nullable=False),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("amount", sa.Float(), nullable=True),
        sa.Column("raw_text", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_corp_actions"),
        sa.UniqueConstraint("symbol", "ex_date", name="uq_corp_actions_symbol_ex_date"),
    )
    op.create_index("ix_corp_actions_symbol", "corp_actions", ["symbol"])


def downgrade() -> None:
    """Back to the initial corp_actions shape."""
    op.drop_index("ix_corp_actions_symbol", table_name="corp_actions")
    op.drop_table("corp_actions")
    op.create_table(
        "corp_actions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("symbol", sa.String(length=32), nullable=False),
        sa.Column("ex_date", sa.Date(), nullable=False),
        sa.Column("action_type", sa.String(length=16), nullable=False),
        sa.Column("ratio", sa.Float(), nullable=True),
        sa.Column("amount", sa.Float(), nullable=True),
        sa.Column("raw_text", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("symbol", "ex_date", "action_type"),
    )
    op.create_index("ix_corp_actions_symbol", "corp_actions", ["symbol"])
