import pickle
from pathlib import Path

import pytest

from hadith_check.evaluation.datasets import EvalItem, MatchType
from hadith_check.evaluation.isolation import COVER_SHARE, MAX_SIM, Overlap, covers, verdict


def test_contained_in_another_text_is_not_a_negative() -> None:
    v = verdict(20, [Overlap("hadith-api:bukhari:1", s_in_c=MAX_SIM, c_in_s=0.1, c_words=90)])
    assert not v.isolated
    assert (v.reason, v.by) == ("contained in", "hadith-api:bukhari:1")


def test_covered_by_another_text_is_not_a_negative() -> None:
    # Bukhari 3619 / 3618 pattern: the other text is most of this one, plus a little more.
    v = verdict(28, [Overlap("hadith-api:bukhari:3618", s_in_c=0.39, c_in_s=0.61, c_words=21)])
    assert not v.isolated
    assert v.reason == "covered by"


def test_a_short_saying_inside_a_longer_text_keeps_it_a_negative() -> None:
    # "الدال على الخير كفاعله" (4 words) inside a 40-word text: the text is not in the
    # corpus, and FOUND on it would be wrong.
    assert verdict(40, [Overlap("hadith-api:dehlawi:5", 0.05, 1.0, 4)]).isolated
    assert not covers(1.0, 4, 40)
    assert covers(MAX_SIM, int(COVER_SHARE * 40), 40)


def test_no_overlap_is_a_negative() -> None:
    assert verdict(30, []).isolated
    assert verdict(30, [Overlap("k", 0.3, 0.3, 30)]).isolated


def test_heldout_source_is_read_from_the_notes() -> None:
    from hadith_check.evaluation.run import heldout_source

    it = EvalItem(
        "t1",
        "ar",
        MatchType.NOT_IN_CORPUS,
        [],
        "x",
        notes="held-out hadith hadith-api:muslim:3642; truncate(0.6-1.0)",
    )
    assert heldout_source(it) == "hadith-api:muslim:3642"
    assert (
        heldout_source(EvalItem("t2", "ar", MatchType.EXACT, ["k"], "x", notes="verbatim matn"))
        is None
    )


def test_search_cache_is_reused_per_item(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from hadith_check.evaluation import run as runner

    monkeypatch.setattr(runner, "CACHE", tmp_path)
    old = [runner.Searched(EvalItem("a", "ar", MatchType.EXACT, ["k"], "x"), [], 1.0, [])]
    (tmp_path / "n.pkl").write_bytes(pickle.dumps(old))
    searched: list[str] = []

    def fake_search(retriever, items, exclude, label, split_merged=False, extra_exclude=None):  # type: ignore[no-untyped-def]
        searched.extend(it.id for it in items)
        return [runner.Searched(it, [], 2.0, []) for it in items]

    class Retr:
        def search(self, q: str) -> None:
            return None

    monkeypatch.setattr(runner, "search_items", fake_search)
    items = [EvalItem("b", "ar", MatchType.EXACT, ["k"], "y"), old[0].item]
    out = runner._search_cached(Retr(), "n", items, set(), False)  # type: ignore[arg-type]
    assert searched == ["b"]  # only the new item is searched
    assert [s.item.id for s in out] == ["b", "a"]  # in the requested order
    again = runner._search_cached(Retr(), "n", items, set(), False)  # type: ignore[arg-type]
    assert searched == ["b"]
    assert [s.latency_ms for s in again] == [2.0, 1.0]
