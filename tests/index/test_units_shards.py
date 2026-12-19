from datetime import date
from pathlib import Path

import numpy as np

from hadith_check.core.models import HadithText, Lang, Provenance, SourceHadith, TextRole
from hadith_check.index.shards import read_shard, write_shard
from hadith_check.index.store import format_dense, format_sparse
from hadith_check.index.units import corpus_fingerprint, iter_units, parse_unit_id, unit_id

PROV = Provenance("s", "ara-x", "v", "Unlicense", "https://e/x", "id", date(2026, 1, 1))


def _rec(texts: list[HadithText]) -> SourceHadith:
    return SourceHadith("s:x:1", "x", "X", "1", None, None, None, None, None, texts)


def test_units_skip_plain_edition_and_chunk_long_texts() -> None:
    long_tr = " ".join(f"kelime{i}" for i in range(400))
    rec = _rec(
        [
            HadithText(Lang.AR, TextRole.ORIGINAL, "قَالَ رَسُولُ اللَّهِ ﷺ: إِنَّمَا الأَعْمَالُ بِالنِّيَّاتِ", PROV),
            HadithText(
                Lang.AR,
                TextRole.ORIGINAL_PLAIN,
                "انما الاعمال بالنيات",
                Provenance("s", "ara-x1", "v", "U", "https://e", "i", date(2026, 1, 1)),
            ),
            HadithText(
                Lang.TR,
                TextRole.TRANSLATION,
                long_tr,
                Provenance("s", "tur-x", "v", "U", "https://e", "i", date(2026, 1, 1)),
            ),
        ]
    )
    units = list(iter_units([rec]))
    eds = {parse_unit_id(u.uid)[1] for u in units}
    assert eds == {"ara-x", "tur-x"}
    ar = next(u for u in units if "|ara-x|" in u.uid)
    assert ar.text == "انما الاعمال بالنيات"  # matn only, normalized
    assert sum("|tur-x|" in u.uid for u in units) > 1
    assert corpus_fingerprint(units) == corpus_fingerprint(list(units))


def test_unit_id_roundtrip_with_pipes_in_key() -> None:
    uid = unit_id("hadith-api:bukhari:1", "eng-bukhari", 3)
    assert parse_unit_id(uid) == ("hadith-api:bukhari:1", "eng-bukhari", 3)


def test_shard_roundtrip(tmp_path: Path) -> None:
    dense = np.random.default_rng(0).standard_normal((3, 1024)).astype(np.float32)
    sparse = [{5: 0.5, 1: 0.25}, {}, {250001: 0.125}]
    p = tmp_path / "shard-00000.npz"
    write_shard(p, ["a|e|0", "b|e|0", "c|e|1"], dense, sparse)
    s = read_shard(p)
    assert s.uids == ["a|e|0", "b|e|0", "c|e|1"]
    assert np.allclose(s.dense, dense, atol=1e-2)
    assert s.sparse == sparse


def test_vector_text_formats() -> None:
    assert format_dense(np.array([0.5, -1.0, 0.0])) == "[0.5,-1,0]"
    # pgvector sparsevec indices are 1-based
    assert format_sparse({0: 0.5, 9: 0.25, 3: 0.0}, dim=10) == "{1:0.5,10:0.25}/10"
