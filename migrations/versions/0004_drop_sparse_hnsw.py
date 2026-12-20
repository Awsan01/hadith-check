"""Drop the HNSW index on text_chunks.sparse.

HNSW graph search does not work for bge-m3's very sparse vectors: a query has about 15
non-zero terms out of 250,002, so most graph neighbours share no term with it and the
greedy search returns texts with an inner product of zero. An exact scan of the column
is correct and takes about 20 ms for 128k chunks.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-20
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_text_chunks_sparse_hnsw")


def downgrade() -> None:
    op.execute(
        "CREATE INDEX ix_text_chunks_sparse_hnsw ON text_chunks "
        "USING hnsw (sparse sparsevec_ip_ops) WITH (m = 16, ef_construction = 64)"
    )
