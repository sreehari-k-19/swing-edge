"""name signals unique constraint

Revision ID: 682e52dd0b76
Revises: b5f4cf43f86a
Create Date: 2026-12-13 12:24:02.836737+00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "682e52dd0b76"
down_revision: str | Sequence[str] | None = "b5f4cf43f86a"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Give the `signals` unique constraint its conventional name where it has none.

    Databases created before the naming convention have an unnamed constraint, which
    Alembic reports as drift. The table is unused (never written); refuse if it has rows.
    """
    bind = op.get_bind()
    uniques = sa.inspect(bind).get_unique_constraints("signals")
    if all(u.get("name") for u in uniques):
        return  # already named (fresh databases): nothing to do
    count = bind.execute(sa.text("SELECT COUNT(*) FROM signals")).scalar()
    if count:
        raise RuntimeError(f"signals has {count} rows; migrate them by hand first")
    op.drop_table("signals")
    op.create_table(
        "signals",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("symbol", sa.String(length=32), nullable=False),
        sa.Column("as_of", sa.Date(), nullable=False),
        sa.Column("setup", sa.String(length=32), nullable=False),
        sa.Column("regime", sa.String(length=16), nullable=False),
        sa.Column("close", sa.Float(), nullable=False),
        sa.Column("score", sa.Float(), nullable=False),
        sa.Column("features", sa.JSON(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_signals")),
        sa.UniqueConstraint("symbol", "as_of", "setup", name=op.f("uq_signals_symbol_as_of_setup")),
    )
    op.create_index(op.f("ix_signals_as_of"), "signals", ["as_of"], unique=False)


def downgrade() -> None:
    """Nothing to undo: the named constraint is what the model expects."""
