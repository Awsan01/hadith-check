"""Database schema (SQLAlchemy Core). Alembic migrations mirror these definitions.

Provenance is stored on every text and grade row (source, edition, version, license,
URL, upstream id, retrieval date) so that each record can be traced on its own.
"""

from __future__ import annotations

from pgvector.sqlalchemy import SPARSEVEC, VECTOR
from sqlalchemy import (
    BigInteger,
    Column,
    Date,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    Table,
    Text,
    UniqueConstraint,
)

__all__ = ["collections", "grades", "hadith_texts", "hadiths", "metadata", "text_chunks"]

metadata = MetaData()


def _provenance() -> list[Column[object]]:
    return [
        Column("source", Text, nullable=False),
        Column("edition", Text, nullable=False),
        Column("version", Text, nullable=False),
        Column("license", Text, nullable=False),
        Column("url", Text, nullable=False),
        Column("upstream_id", Text, nullable=False),
        Column("retrieved_at", Date, nullable=False),
    ]


collections = Table(
    "collections",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("slug", Text, nullable=False, unique=True),
    Column("name", Text, nullable=False),
)

hadiths = Table(
    "hadiths",
    metadata,
    Column("id", BigInteger, primary_key=True),
    Column("key", Text, nullable=False, unique=True),
    Column("collection_id", Integer, ForeignKey("collections.id"), nullable=False),
    Column("number", Text, nullable=False),
    Column("arabic_number", Text),
    Column("book_ref", Integer),
    Column("hadith_in_book", Integer),
    Column("section_name", Text),
    Column("source_url", Text),
    # Hadiths with the same normalized Arabic matn share a cluster (dedup/linking).
    Column("cluster_id", BigInteger),
    UniqueConstraint("collection_id", "number", name="uq_hadiths_collection_number"),
)
Index("ix_hadiths_cluster_id", hadiths.c.cluster_id)

hadith_texts = Table(
    "hadith_texts",
    metadata,
    Column("id", BigInteger, primary_key=True),
    Column("hadith_id", BigInteger, ForeignKey("hadiths.id", ondelete="CASCADE"), nullable=False),
    Column("lang", Text, nullable=False),
    Column("role", Text, nullable=False),
    Column("text", Text, nullable=False),  # verbatim, for display
    Column("translator", Text),  # as stated by the source
    Column("takhrij", Text),  # the source's attribution line, verbatim
    Column("search_text", Text, nullable=False),  # normalized full text
    Column("matn", Text, nullable=False),  # verbatim slice of text
    Column("matn_search", Text, nullable=False),  # normalized matn
    Column("split_method", Text, nullable=False),
    Column("matn_hash", Text, nullable=False),  # sha256 of matn_search
    *_provenance(),
    UniqueConstraint("hadith_id", "edition", name="uq_hadith_texts_hadith_edition"),
)
Index("ix_hadith_texts_hadith_id", hadith_texts.c.hadith_id)
Index("ix_hadith_texts_matn_hash", hadith_texts.c.matn_hash)
Index(
    "ix_hadith_texts_matn_search_trgm",
    hadith_texts.c.matn_search,
    postgresql_using="gin",
    postgresql_ops={"matn_search": "gin_trgm_ops"},
)

grades = Table(
    "grades",
    metadata,
    Column("id", BigInteger, primary_key=True),
    Column("hadith_id", BigInteger, ForeignKey("hadiths.id", ondelete="CASCADE"), nullable=False),
    Column("grader", Text, nullable=False),  # verbatim
    Column("grade", Text, nullable=False),  # verbatim
    *_provenance(),
    UniqueConstraint("hadith_id", "grader", "grade", "edition", name="uq_grades"),
)
Index("ix_grades_hadith_id", grades.c.hadith_id)

text_chunks = Table(
    "text_chunks",
    metadata,
    Column("id", BigInteger, primary_key=True),
    Column(
        "text_id", BigInteger, ForeignKey("hadith_texts.id", ondelete="CASCADE"), nullable=False
    ),
    Column("chunk_no", Integer, nullable=False),
    Column("model", Text, nullable=False),  # e.g. "BAAI/bge-m3@5617a9f6"
    Column("dense", VECTOR(1024), nullable=False),
    Column("sparse", SPARSEVEC(250002), nullable=False),
    UniqueConstraint("text_id", "chunk_no", "model", name="uq_text_chunks"),
)
Index("ix_text_chunks_text_id", text_chunks.c.text_id)
Index(
    "ix_text_chunks_dense_hnsw",
    text_chunks.c.dense,
    postgresql_using="hnsw",
    postgresql_with={"m": 16, "ef_construction": 64},
    postgresql_ops={"dense": "vector_cosine_ops"},
)
Index(
    "ix_text_chunks_sparse_hnsw",
    text_chunks.c.sparse,
    postgresql_using="hnsw",
    postgresql_with={"m": 16, "ef_construction": 64},
    postgresql_ops={"sparse": "sparsevec_ip_ops"},
)
