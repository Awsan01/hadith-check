import json
from pathlib import Path

import pytest

from hadith_check.core.decision import Candidate, Status, Thresholds, decide, margin
from hadith_check.core.fusion import rrf
from hadith_check.core.segment import MAX_SEGMENTS, segment


def test_rrf_scores_and_order() -> None:
    fused = rrf([["a", "b", "c"], ["b", "a"], ["b"]], k=60)
    assert [d for d, _ in fused] == ["b", "a", "c"]
    scores = dict(fused)
    assert scores["b"] == pytest.approx(1 / 62 + 1 / 61 + 1 / 61)
    assert scores["c"] == pytest.approx(1 / 63)


def test_rrf_counts_duplicates_once_and_breaks_ties_by_first_seen() -> None:
    fused = rrf([["x", "x", "y"], ["y", "x"]], k=1)
    assert dict(fused)["x"] == pytest.approx(1 / 2 + 1 / 3)
    assert [d for d, _ in rrf([["p"], ["q"]])] == ["p", "q"]


def _c(cid: int, dense: float = 0.0, lexical: float = 0.0) -> Candidate:
    return Candidate(cluster_id=cid, hadith_ids=[cid], dense=dense, lexical=lexical)


TH = Thresholds(
    found_lexical=0.8, found_dense=0.85, found_margin=0.05, closest_dense=0.7, closest_lexical=0.5
)


def test_found_by_lexical() -> None:
    d = decide([_c(1, dense=0.5, lexical=0.9), _c(2, dense=0.6)], TH)
    assert d.status is Status.FOUND
    assert [c.cluster_id for c in d.candidates] == [1]


def test_found_by_dense_needs_margin() -> None:
    assert decide([_c(1, dense=0.9), _c(2, dense=0.8)], TH).status is Status.FOUND
    d = decide([_c(1, dense=0.9), _c(2, dense=0.88), _c(3, dense=0.2)], TH)
    assert d.status is Status.CLOSEST
    assert [c.cluster_id for c in d.candidates] == [1, 2]


def test_closest_and_not_found() -> None:
    assert decide([_c(1, dense=0.72)], Thresholds(found_dense=0.99)).status is Status.CLOSEST
    assert decide([_c(1, dense=0.3, lexical=0.2)], TH).status is Status.NOT_FOUND
    assert decide([], TH).status is Status.NOT_FOUND


def test_closest_is_capped() -> None:
    cands = [_c(i, dense=0.75) for i in range(6)]
    assert len(decide(cands, TH).candidates) == TH.max_closest


def test_margin() -> None:
    assert margin([]) == 0.0
    assert margin([_c(1, dense=0.7)]) == pytest.approx(0.7)
    assert margin([_c(1, dense=0.9), _c(2, dense=0.95)]) == pytest.approx(-0.05)


def test_thresholds_roundtrip(tmp_path: Path) -> None:
    p = tmp_path / "t.json"
    p.write_text(json.dumps({**TH.to_dict(), "note": "ignored"}))
    assert Thresholds.load(p) == TH


def test_segment_single_paragraph() -> None:
    assert segment("  إنما الأعمال بالنيات وإنما لكل امرئ ما نوى ") == [
        "إنما الأعمال بالنيات وإنما لكل امرئ ما نوى"
    ]


def test_segment_paragraphs_and_tiny_fragments() -> None:
    msg = "قال رسول الله ﷺ من صام رمضان إيمانا\n\nانشر تؤجر\n\nالحديث الثاني هنا وهو طويل بما يكفي"
    assert segment(msg) == [
        "قال رسول الله ﷺ من صام رمضان إيمانا",
        "الحديث الثاني هنا وهو طويل بما يكفي",
    ]


def test_segment_prefers_long_quotes() -> None:
    msg = "عن أبي هريرة قال: قال رسول الله ﷺ: «من صام رمضان إيمانا واحتسابا غفر له» رواه البخاري"
    assert segment(msg) == ["من صام رمضان إيمانا واحتسابا غفر له"]


def test_segment_numbered_list() -> None:
    msg = (
        "Hadiths:\n1. first hadith text is here\n2. second hadith text is here\n"
        "٣- الحديث الثالث هنا كاملا"
    )
    assert segment(msg) == [
        "first hadith text is here",
        "second hadith text is here",
        "الحديث الثالث هنا كاملا",
    ]


def test_segment_short_message_kept_whole_and_capped() -> None:
    assert segment("صلوا علي") == ["صلوا علي"]
    assert segment("") == []
    many = "\n\n".join(f"segment number {i} has words" for i in range(9))
    assert len(segment(many)) == MAX_SEGMENTS


def test_features_and_model_decision() -> None:
    from hadith_check.core.decision import FEATURES, features, probability

    top = Candidate(
        1,
        [1],
        rrf=0.05,
        dense=0.9,
        sparse=0.5,
        lexical=1.0,
        ranks={"dense": 1, "sparse": 1, "lexical": 2},
    )
    other = Candidate(2, [2], rrf=0.03, dense=0.7, sparse=0.2, lexical=0.4)
    f = features([top, other])
    assert set(f) == set(FEATURES)
    assert f["dense_margin"] == pytest.approx(0.2)
    assert f["lexical_margin"] == pytest.approx(0.6)
    assert f["agree"] == pytest.approx(2 / 3)
    assert f["lexical_ties"] == pytest.approx(0.0)
    assert f["rrf_margin"] == pytest.approx(2.0)
    assert features([]) == dict.fromkeys(FEATURES, 0.0)

    model = {"bias": -5.0, "lexical_margin": 10.0}
    assert probability(f, model) > 0.7
    th = Thresholds(model=model, found_prob=0.7, closest_prob=0.3)
    d = decide([top, other], th)
    assert d.status is Status.FOUND
    assert d.probability is not None
    weak = Candidate(3, [3], dense=0.5, lexical=0.45)
    assert (
        decide([weak, other], Thresholds(model=model, found_prob=0.9, closest_prob=0.01)).status
        is Status.CLOSEST
    )
    assert (
        decide([weak, other], Thresholds(model=model, found_prob=0.9, closest_prob=0.5)).status
        is Status.NOT_FOUND
    )


def test_model_thresholds_roundtrip(tmp_path: Path) -> None:
    th = Thresholds(model={"bias": 0.5, "dense": 2.0}, found_prob=0.8, closest_prob=0.4)
    p = tmp_path / "t.json"
    p.write_text(json.dumps(th.to_dict()))
    assert Thresholds.load(p) == th


def test_thresholds_reject_a_non_weight_model(tmp_path: Path) -> None:
    p = tmp_path / "t.json"
    p.write_text(json.dumps({"model": "BAAI/bge-m3@5617a9f6"}))
    with pytest.raises(ValueError, match="weights"):
        Thresholds.load(p)


def test_installed_thresholds_are_a_usable_model() -> None:
    from hadith_check.core.decision import FEATURES
    from hadith_check.search.pipeline import default_thresholds

    th = default_thresholds()
    assert th.model is not None
    assert set(th.model) == {*FEATURES, "bias"}
    assert 0 < th.closest_prob <= th.found_prob < 1
