"""Initial schema: collections, hadiths, texts and grades with provenance.

Revision ID: 0001
Revises:
Create Date: 2026-12-19
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _provenance() -> list[sa.Column[object]]:
    return [
        sa.Column("source", sa.Text, nullable=False),
        sa.Column("edition", sa.Text, nullable=False),
        sa.Column("version", sa.Text, nullable=False),
        sa.Column("license", sa.Text, nullable=False),
        sa.Column("url", sa.Text, nullable=False),
        sa.Column("upstream_id", sa.Text, nullable=False),
        sa.Column("retrieved_at", sa.Date, nullable=False),
    ]


def upgrade() -> None:
    # Extensions are created by the database owner/superuser at provisioning time
    # (deploy/postgres/init.sql). IF NOT EXISTS makes this a no-op for the app user.
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    op.create_table(
        "collections",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("slug", sa.Text, nullable=False, unique=True),
        sa.Column("name", sa.Text, nullable=False),
    )
    op.create_table(
        "hadiths",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("key", sa.Text, nullable=False, unique=True),
        sa.Column("collection_id", sa.Integer, sa.ForeignKey("collections.id"), nullable=False),
        sa.Column("number", sa.Text, nullable=False),
        sa.Column("arabic_number", sa.Text),
        sa.Column("book_ref", sa.Integer),
        sa.Column("hadith_in_book", sa.Integer),
        sa.Column("section_name", sa.Text),
        sa.Column("source_url", sa.Text),
        sa.Column("cluster_id", sa.BigInteger),
        sa.UniqueConstraint("collection_id", "number", name="uq_hadiths_collection_number"),
    )
    op.create_index("ix_hadiths_cluster_id", "hadiths", ["cluster_id"])

    op.create_table(
        "hadith_texts",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column(
            "hadith_id",
            sa.BigInteger,
            sa.ForeignKey("hadiths.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("lang", sa.Text, nullable=False),
        sa.Column("role", sa.Text, nullable=False),
        sa.Column("text", sa.Text, nullable=False),
        sa.Column("translator", sa.Text),
        sa.Column("search_text", sa.Text, nullable=False),
        sa.Column("matn", sa.Text, nullable=False),
        sa.Column("matn_search", sa.Text, nullable=False),
        sa.Column("split_method", sa.Text, nullable=False),
        sa.Column("matn_hash", sa.Text, nullable=False),
        *_provenance(),
        sa.UniqueConstraint("hadith_id", "edition", name="uq_hadith_texts_hadith_edition"),
    )
    op.create_index("ix_hadith_texts_hadith_id", "hadith_texts", ["hadith_id"])
    op.create_index("ix_hadith_texts_matn_hash", "hadith_texts", ["matn_hash"])
    op.execute(
        "CREATE INDEX ix_hadith_texts_matn_search_trgm "
        "ON hadith_texts USING gin (matn_search gin_trgm_ops)"
    )

    op.create_table(
        "grades",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column(
            "hadith_id",
            sa.BigInteger,
            sa.ForeignKey("hadiths.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("grader", sa.Text, nullable=False),
        sa.Column("grade", sa.Text, nullable=False),
        *_provenance(),
        sa.UniqueConstraint("hadith_id", "grader", "grade", "edition", name="uq_grades"),
    )
    op.create_index("ix_grades_hadith_id", "grades", ["hadith_id"])


def downgrade() -> None:
    op.drop_table("grades")
    op.drop_table("hadith_texts")
    op.drop_table("hadiths")
    op.drop_table("collections")
