"""news filings table

Revision ID: f232c54509ab
Revises: 5660cf2aa8f6
Create Date: 2026-12-13 08:07:57.580113+00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f232c54509ab"
down_revision: str | Sequence[str] | None = "5660cf2aa8f6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _require_empty() -> None:
    # The old `news` table was a never-written placeholder; refuse to drop real rows.
    count = op.get_bind().execute(sa.text("SELECT COUNT(*) FROM news")).scalar()
    if count:
        raise RuntimeError(f"news has {count} rows; migrate them by hand before upgrading")


def upgrade() -> None:
    """Replace the empty placeholder `news` table with the filings table.

    Drop + create instead of ALTER: older databases have an unnamed unique
    constraint on `url_hash` that batch mode cannot address by name.
    """
    _require_empty()
    op.drop_table("news")
    op.create_table(
        "news",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("uid", sa.String(length=48), nullable=False),
        sa.Column("symbol", sa.String(length=32), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("known_from", sa.Date(), nullable=False),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("category", sa.String(length=160), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("url", sa.Text(), nullable=True),
        sa.Column("sentiment_label", sa.String(length=8), nullable=True),
        sa.Column("sentiment_score", sa.Float(), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_news")),
        sa.UniqueConstraint("uid", name=op.f("uq_news_uid")),
    )
    op.create_index(op.f("ix_news_known_from"), "news", ["known_from"], unique=False)
    op.create_index("ix_news_symbol_known_from", "news", ["symbol", "known_from"], unique=False)


def downgrade() -> None:
    """Back to the empty placeholder table (filings are dropped)."""
    op.drop_table("news")
    op.create_table(
        "news",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("url_hash", sa.String(length=64), nullable=False),
        sa.Column("symbol", sa.String(length=32), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("source", sa.String(length=64), nullable=False),
        sa.Column("sentiment", sa.Float(), nullable=True),
        sa.Column("risk_flag", sa.Boolean(), nullable=True),
        sa.Column("risk_reason", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_news")),
        sa.UniqueConstraint("url_hash", name=op.f("uq_news_url_hash")),
    )
    op.create_index(op.f("ix_news_published_at"), "news", ["published_at"], unique=False)
    op.create_index(op.f("ix_news_symbol"), "news", ["symbol"], unique=False)
