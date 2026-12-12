"""events known_from

Revision ID: a645a8ac087f
Revises: f83dd40c7cd6
Create Date: 2026-12-12 05:44:03.713575+00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a645a8ac087f"
down_revision: str | Sequence[str] | None = "f83dd40c7cd6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Rebuild events (empty so far) with a point-in-time known_from column."""
    op.drop_table("events")
    op.create_table(
        "events",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("symbol", sa.String(length=32), nullable=False),
        sa.Column("event_date", sa.Date(), nullable=False),
        sa.Column("event_type", sa.String(length=32), nullable=False),
        sa.Column("known_from", sa.Date(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_events"),
        sa.UniqueConstraint(
            "symbol", "event_date", "event_type", name="uq_events_symbol_event_date_event_type"
        ),
    )
    op.create_index("ix_events_symbol", "events", ["symbol"])
    op.create_index("ix_events_event_date", "events", ["event_date"])


def downgrade() -> None:
    """Back to the initial events shape."""
    op.drop_index("ix_events_event_date", table_name="events")
    op.drop_index("ix_events_symbol", table_name="events")
    op.drop_table("events")
    op.create_table(
        "events",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("symbol", sa.String(length=32), nullable=False),
        sa.Column("event_date", sa.Date(), nullable=False),
        sa.Column("event_type", sa.String(length=32), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("symbol", "event_date", "event_type"),
    )
    op.create_index("ix_events_symbol", "events", ["symbol"])
    op.create_index("ix_events_event_date", "events", ["event_date"])
