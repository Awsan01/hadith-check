"""Add text_chunks: bge-m3 dense and sparse vectors per chunk of each indexed text.

HNSW indexes are created on the empty table; the importer drops and recreates them
around a bulk load, which is much faster than incremental HNSW inserts.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-19
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import SPARSEVEC, VECTOR

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "text_chunks",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column(
            "text_id",
            sa.BigInteger,
            sa.ForeignKey("hadith_texts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("chunk_no", sa.Integer, nullable=False),
        sa.Column("model", sa.Text, nullable=False),
        sa.Column("dense", VECTOR(1024), nullable=False),
        sa.Column("sparse", SPARSEVEC(250002), nullable=False),
        sa.UniqueConstraint("text_id", "chunk_no", "model", name="uq_text_chunks"),
    )
    op.create_index("ix_text_chunks_text_id", "text_chunks", ["text_id"])
    op.execute(
        "CREATE INDEX ix_text_chunks_dense_hnsw ON text_chunks "
        "USING hnsw (dense vector_cosine_ops) WITH (m = 16, ef_construction = 64)"
    )
    op.execute(
        "CREATE INDEX ix_text_chunks_sparse_hnsw ON text_chunks "
        "USING hnsw (sparse sparsevec_ip_ops) WITH (m = 16, ef_construction = 64)"
    )


def downgrade() -> None:
    op.drop_table("text_chunks")
