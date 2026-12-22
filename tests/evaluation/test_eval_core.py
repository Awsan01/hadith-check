import random
from pathlib import Path

import pytest

from hadith_check.evaluation.calibrate import SegmentFeatures, calibrate
from hadith_check.evaluation.datasets import EvalItem, MatchType, read_jsonl, write_jsonl
from hadith_check.evaluation.generate import GenConfig, split_of
from hadith_check.evaluation.metrics import ItemOutcome, SegmentOutcome, summarize, summarize_groups
from hadith_check.evaluation.noise import drop_words, strip_diacritics, swap_words, truncate, typos


def test_noise_is_seeded_and_bounded() -> None:
    t = "قَالَ رَسُولُ اللَّهِ صلى الله عليه وسلم إِنَّمَا الأَعْمَالُ بِالنِّيَّاتِ وَإِنَّمَا لِكُلِّ امْرِئٍ مَا نَوَى"
    a = typos(drop_words(t, random.Random(1), 0.2), random.Random(2), 0.1)
    b = typos(drop_words(t, random.Random(1), 0.2), random.Random(2), 0.1)
    assert a == b
    assert strip_diacritics("إِنَّمَا") == "إنما"
    tr = truncate(t, random.Random(3), 0.4, 0.6)
    assert tr in t
    assert 4 <= len(tr.split()) <= len(t.split())
    assert sorted(swap_words(t, random.Random(4), 3).split()) == sorted(t.split())
    assert drop_words("a b c", random.Random(5), 1.0) == "a b c"  # never below 3 words


def test_dataset_roundtrip(tmp_path: Path) -> None:
    items = [
        EvalItem("x1", "ar", MatchType.EXACT, ["hadith-api:bukhari:1"], "نص", notes="n"),
        EvalItem("x2", "en", MatchType.NOT_HADITH, [], "hello there"),
    ]
    p = tmp_path / "d.jsonl"
    assert write_jsonl(p, items) == 2
    back = read_jsonl(p)
    assert back == items
    assert back[1].is_negative
    assert not back[0].is_negative


def test_committed_datasets_are_valid() -> None:
    root = Path(__file__).resolve().parents[2] / "eval" / "datasets"
    for name in ("synthetic_dev.jsonl", "synthetic_test.jsonl", "not_hadith.jsonl"):
        items = read_jsonl(root / name)
        assert items
        for it in items:
            assert it.input_text
            assert bool(it.gold_hadith_ids) != it.is_negative
            # Queries are never built from HadeethEnc texts (its terms forbid edits).
            assert not any(k.startswith("hadeethenc:") for k in it.gold_hadith_ids)


def test_split_is_deterministic() -> None:
    cfg = GenConfig()
    assert split_of("hadith-api:bukhari:1", cfg) == split_of("hadith-api:bukhari:1", cfg)
    splits = {split_of(f"k{i}", cfg) for i in range(500)}
    assert splits == {"dev", "test", "heldout"}


def _o(
    gold: set[int],
    segs: list[tuple[str, list[int], list[int]]],
    neg: bool = False,
    mt: str = "exact",
    lang: str = "ar",
    ms: float = 10.0,
) -> ItemOutcome:
    return ItemOutcome("i", mt, lang, neg, gold, [SegmentOutcome(s, r, d) for s, r, d in segs], ms)


def test_summarize_metrics() -> None:
    outs = [
        _o({1}, [("FOUND", [1, 2, 3], [1])]),  # hit@1, correct FOUND
        _o({5}, [("FOUND", [2, 5], [2])]),  # hit@5 at rank 2, wrong FOUND
        _o({7}, [("CLOSEST", [8, 9, 7], [8, 9, 7])], ms=30.0),  # CLOSEST with gold
        _o(set(), [("NOT_FOUND", [4], [])], neg=True, mt="not_hadith"),
        _o(set(), [("FOUND", [4], [4])], neg=True, mt="not_in_corpus"),
    ]
    s = summarize(outs)
    assert s["positives"] == 3
    assert s["negatives"] == 2
    assert s["recall@1"] == pytest.approx(1 / 3)
    assert s["recall@5"] == pytest.approx(1.0)
    assert s["mrr"] == pytest.approx((1 + 1 / 2 + 1 / 3) / 3)
    assert s["found_segments"] == 3
    assert s["found_precision"] == pytest.approx(1 / 3)
    assert s["coverage"] == pytest.approx(2 / 3)
    assert s["closest_rate"] == pytest.approx(1 / 3)
    assert s["closest_has_gold"] == pytest.approx(1.0)
    assert s["not_found_accuracy"] == pytest.approx(0.5)
    assert s["false_found_on_negatives"] == pytest.approx(0.5)
    groups = summarize_groups(outs)
    assert set(groups["match_type"]) == {"exact", "not_hadith", "not_in_corpus"}


def test_merged_recall_counts_each_gold() -> None:
    o = _o({1, 2}, [("FOUND", [1], [1]), ("NOT_FOUND", [9], [])], mt="merged")
    assert summarize([o])["recall@1"] == pytest.approx(0.5)
    assert o.merged_ranking() == [1, 9]


def test_calibrate_meets_target_precision() -> None:
    rng = random.Random(0)
    feats = []
    for _ in range(300):  # clear positives: high lexical or high dense, correct
        feats.append(SegmentFeatures(rng.uniform(0.85, 1), rng.uniform(0.8, 1), 0.1, True, False))
    for _ in range(100):  # ambiguous positives: mid scores, half wrong
        feats.append(
            SegmentFeatures(
                rng.uniform(0.4, 0.7), rng.uniform(0.6, 0.8), 0.01, rng.random() < 0.5, False
            )
        )
    for _ in range(100):  # negatives
        feats.append(
            SegmentFeatures(rng.uniform(0.0, 0.5), rng.uniform(0.3, 0.7), 0.02, False, True)
        )
    th, stats = calibrate(feats, target=0.97)
    assert stats["dev_found_precision"] >= 0.97
    assert stats["dev_found_correct"] >= 290
    assert th.closest_dense <= th.found_dense
    neg_dense = sorted(f.dense for f in feats if f.negative)
    kept = sum(d < th.closest_dense for d in neg_dense) / len(neg_dense)
    assert kept >= 0.9


def test_calibrate_model_out_of_fold() -> None:
    from hadith_check.core.decision import FEATURES
    from hadith_check.evaluation.calibrate import LabeledSegment, calibrate_model

    rng = random.Random(3)

    def seg(good: bool, negative: bool = False) -> LabeledSegment:
        base = 0.8 if good else 0.2
        x = {k: base + rng.uniform(-0.15, 0.15) for k in FEATURES}
        return LabeledSegment(x=x, top_correct=good, negative=negative)

    segs = [seg(True) for _ in range(300)] + [seg(False) for _ in range(150)]
    segs += [seg(False, negative=True) for _ in range(100)]
    th, stats = calibrate_model(segs, target=0.97)
    assert th.model is not None
    assert set(th.model) == {*FEATURES, "bias"}
    assert stats["dev_found_precision"] >= 0.97
    assert stats["dev_found_correct"] >= 250
    assert th.closest_prob <= th.found_prob


def test_calibrate_model_caps_found_on_not_in_corpus_texts() -> None:
    from hadith_check.core.decision import FEATURES
    from hadith_check.evaluation.calibrate import LabeledSegment, calibrate_model

    rng = random.Random(5)

    def seg(base: float, good: bool, negative: bool, group: str) -> LabeledSegment:
        x = {k: base + rng.uniform(-0.2, 0.2) for k in FEATURES}
        return LabeledSegment(x=x, top_correct=good, negative=negative, group=group)

    segs = [seg(0.8, True, False, f"p{n}") for n in range(300)]
    # Negatives that look a lot like positives: without the cap some would be FOUND.
    segs += [seg(0.65, False, True, f"n{n}") for n in range(200)]
    _, loose = calibrate_model(segs, target=0.6)
    _, capped = calibrate_model(segs, target=0.6, neg_found_max=0.005)
    assert loose["dev_negative_found_rate"] > 0.005
    assert capped["dev_negative_found_rate"] <= 0.005
    assert capped["negative_found_max"] == 0.005
    assert capped["dev_found_correct"] <= loose["dev_found_correct"]


def test_q9_precision_counts_the_listed_similar_wording() -> None:
    from hadith_check.evaluation.metrics import ItemOutcome, SegmentOutcome

    o = ItemOutcome("i", "exact", "ar", False, {7})
    # FOUND shows cluster 3 as the best-matching wording and lists 7 as similar wording.
    o.segments = [SegmentOutcome("FOUND", [3, 7], [3], similar_clusters=[7])]
    r = summarize([o])
    assert r["found_precision"] == 1.0
    assert r["found_precision_strict"] == 0.0
    assert r["found_with_similar"] == 1


def test_negative_found_and_closest_split() -> None:
    from hadith_check.evaluation.metrics import ItemOutcome, SegmentOutcome, wilson_upper

    def neg(status: str) -> ItemOutcome:
        o = ItemOutcome(status, "not_in_corpus", "ar", True, set())
        o.segments = [SegmentOutcome(status, [1], [1] if status != "NOT_FOUND" else [])]
        return o

    outs = [neg("FOUND"), neg("CLOSEST"), neg("CLOSEST")] + [neg("NOT_FOUND")] * 97
    r = summarize(outs)
    assert r["negatives_found"] == 1
    assert r["negatives_closest"] == 2
    assert r["false_found_on_negatives"] == pytest.approx(0.01)
    assert r["false_found_upper95"] == pytest.approx(wilson_upper(1, 100))
    assert wilson_upper(0, 0) is None
    assert 0.0 < wilson_upper(0, 180) < 0.03  # type: ignore[operator]


def test_leave_out_items_use_only_isolated_single_sources() -> None:
    from hadith_check.evaluation.run import leave_out_items

    items = [
        EvalItem("d1", "ar", MatchType.EXACT, ["hadith-api:a:1"], "نص أول"),
        EvalItem("d2", "ar", MatchType.PARTIAL, ["hadith-api:a:2"], "نص ثان"),  # not isolated
        EvalItem("d3", "ar", MatchType.MERGED, ["hadith-api:a:1", "hadith-api:a:3"], "نصان"),
        EvalItem("d4", "en", MatchType.NOT_HADITH, [], "hello"),
    ]
    out, extra = leave_out_items(
        items, {"hadith-api:a:1", "hadith-api:a:3"}, {"hadith-api:a:1": 11}
    )
    assert [it.id for it in out] == ["d1-lo"]
    assert out[0].match_type is MatchType.LEAVE_OUT
    assert out[0].is_negative
    assert out[0].gold_hadith_ids == []
    assert out[0].input_text == "نص أول"
    assert extra == {"d1-lo": 11}


def test_committed_extra_dev_negatives_are_valid() -> None:
    from hadith_check.evaluation.run import EXTRA_NEGATIVES, extra_source

    items = read_jsonl(EXTRA_NEGATIVES)
    assert len(items) >= 300
    assert len({it.id for it in items}) == len(items)
    for it in items:
        assert it.match_type is MatchType.LEAVE_OUT
        assert it.is_negative
        assert not it.gold_hadith_ids
        assert it.input_text
        src = extra_source(it)
        assert src is not None
        assert src.startswith("hadith-api:")  # never built from HadeethEnc texts
