"""Integration tests against PostgreSQL with pgvector and pg_trgm.

Run with DATABASE_URL pointing at an empty test database, e.g.
DATABASE_URL=postgresql+psycopg://hadith_app@localhost:5432/hadith_check_test
Skipped when DATABASE_URL is not set.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from datetime import date
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, text

from hadith_check.ingest.load import link_clusters, load_hadiths
from hadith_check.sources import hadeethenc
from hadith_check.sources.hadith_api import iter_hadiths
from tests.sources.test_hadeethenc import fixture_manifest as hadeethenc_manifest
from tests.sources.test_hadith_api import fixture_manifest

ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.db


@pytest.fixture(scope="module")
def engine() -> Iterator[Engine]:
    url = os.environ.get("DATABASE_URL")
    if not url:
        pytest.skip("DATABASE_URL not set")
    eng = create_engine(url)
    cfg = Config(str(ROOT / "alembic.ini"))
    with eng.begin() as conn:
        cfg.attributes["connection"] = conn
        command.downgrade(cfg, "base")
        command.upgrade(cfg, "head")
    yield eng
    eng.dispose()


def test_database_locale_treats_arabic_as_alphanumeric(engine: Engine) -> None:
    with engine.connect() as c:
        assert c.execute(text("SELECT 'ب' ~ '^[[:alnum:]]$'")).scalar_one() is True
        assert (
            c.execute(
                text(
                    "SELECT pg_encoding_to_char(encoding) FROM pg_database "
                    "WHERE datname = current_database()"
                )
            ).scalar_one()
            == "UTF8"
        )


def test_pg_trgm_works_on_arabic(engine: Engine) -> None:
    with engine.connect() as c:
        trgms = c.execute(text("SELECT show_trgm('انما الاعمال بالنيات')")).scalar_one()
        assert len(trgms) > 10
        sim_close = c.execute(
            text("SELECT similarity('انما الاعمال بالنيات', 'انما الاعمال بالنيه')")
        ).scalar_one()
        sim_far = c.execute(
            text("SELECT similarity('انما الاعمال بالنيات', 'من صام رمضان ايمانا')")
        ).scalar_one()
        assert sim_close > 0.5 > sim_far


def test_pgvector_available(engine: Engine) -> None:
    with engine.connect() as c:
        d = c.execute(text("SELECT '[1,0,0]'::vector <=> '[0,1,0]'::vector")).scalar_one()
        assert d == pytest.approx(1.0)


def test_load_is_idempotent_and_keeps_provenance(engine: Engine, fixtures_dir: Path) -> None:
    m = fixture_manifest(fixtures_dir)
    for _ in range(2):  # second run must not duplicate anything
        stats = load_hadiths(engine, iter_hadiths(m, fixtures_dir, date(2026, 12, 19)))
    assert stats.hadiths == 4
    with engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM hadiths")).scalar_one() == 4
        n_texts = c.execute(text("SELECT count(*) FROM hadith_texts")).scalar_one()
        assert n_texts == stats.texts
        missing = c.execute(
            text(
                "SELECT count(*) FROM hadith_texts WHERE source = '' OR license = '' "
                "OR version = '' OR url = '' OR upstream_id = ''"
            )
        ).scalar_one()
        assert missing == 0
        g = c.execute(
            text(
                "SELECT grader, grade FROM grades g JOIN hadiths h ON h.id = g.hadith_id "
                "WHERE h.key = 'hadith-api:abudawud:2' ORDER BY grader"
            )
        ).all()
        assert ("Zubair Ali Zai", "Daif") in [tuple(r) for r in g]


def test_trigram_search_finds_hadith(engine: Engine) -> None:
    with engine.connect() as c:
        key = c.execute(
            text(
                "SELECT h.key FROM hadith_texts t JOIN hadiths h ON h.id = t.hadith_id "
                "WHERE t.role = 'original' "
                "ORDER BY similarity(t.matn_search, 'انما الاعمال بالنيات وانما لكل امري ما نوي') "
                "DESC LIMIT 1"
            )
        ).scalar_one()
    assert key == "hadith-api:bukhari:1"


def test_link_clusters(engine: Engine) -> None:
    link_clusters(engine)
    with engine.connect() as c:
        unset = c.execute(text("SELECT count(*) FROM hadiths WHERE cluster_id IS NULL"))
        assert unset.scalar_one() == 0


def test_hadeethenc_loads_with_takhrij_and_links(engine: Engine, fixtures_dir: Path) -> None:
    m = hadeethenc_manifest(fixtures_dir)
    load_hadiths(engine, hadeethenc.iter_hadiths(m, fixtures_dir, date(2026, 12, 19)))
    link_clusters(engine)
    with engine.connect() as c:
        row = c.execute(
            text(
                "SELECT t.takhrij, t.version, t.source FROM hadith_texts t "
                "JOIN hadiths h ON h.id = t.hadith_id "
                "WHERE h.key = 'hadeethenc:2962' AND t.lang = 'ar'"
            )
        ).one()
        assert tuple(row) == ("متفق عليه", "v1.8.0", "hadeethenc")
        graders = (
            c.execute(
                text(
                    "SELECT DISTINCT g.grader FROM grades g JOIN hadiths h ON h.id = g.hadith_id "
                    "WHERE h.key LIKE 'hadeethenc:%'"
                )
            )
            .scalars()
            .all()
        )
        assert graders == ["HadeethEnc.com"]
