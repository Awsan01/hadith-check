"""Add hadith_texts.takhrij: the source's own attribution line, verbatim.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-19
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("hadith_texts", sa.Column("takhrij", sa.Text))


def downgrade() -> None:
    op.drop_column("hadith_texts", "takhrij")
