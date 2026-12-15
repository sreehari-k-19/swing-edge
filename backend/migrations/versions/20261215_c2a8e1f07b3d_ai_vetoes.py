"""ai vetoes

Revision ID: c2a8e1f07b3d
Revises: 2329726dfb2a
Create Date: 2026-12-15 12:00:00.000000+00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c2a8e1f07b3d"
down_revision: str | Sequence[str] | None = "2329726dfb2a"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "ai_vetoes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("as_of", sa.Date(), nullable=False),
        sa.Column("model", sa.String(length=64), nullable=False),
        sa.Column("prompt_hash", sa.String(length=32), nullable=False),
        sa.Column("vetoes", sa.JSON(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ai_vetoes")),
        sa.UniqueConstraint("as_of", name=op.f("uq_ai_vetoes_as_of")),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("ai_vetoes")
