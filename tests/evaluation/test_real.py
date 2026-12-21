import json
from pathlib import Path

import pytest

from hadith_check.evaluation.datasets import MatchType
from hadith_check.evaluation.metrics import ItemOutcome, SegmentOutcome
from hadith_check.evaluation.real import COLUMNS, LabelError, Scored, main, read_labels, render

ROOT = Path(__file__).resolve().parents[2]
HEADER = ",".join(COLUMNS)


def _csv(tmp_path: Path, *rows: str) -> Path:
    p = tmp_path / "messages.csv"
    p.write_text("\n".join([HEADER, *rows]) + "\n", encoding="utf-8")
    return p


def test_template_is_valid_and_only_examples() -> None:
    assert read_labels(ROOT / "eval" / "real" / "template.csv") == []


def test_read_labels(tmp_path: Path) -> None:
    (tmp_path / "images").mkdir()
    (tmp_path / "images" / "s.jpg").write_bytes(b"x")
    p = _csv(
        tmp_path,
        "r1,2026-12-21,whatsapp,ar,exact,hadith-api:bukhari:1;hadeethenc:5,إنما الأعمال,,",
        "r2,2026-12-21,telegram,tr,not_in_corpus,,,s.jpg,",
    )
    items = read_labels(p)
    assert [i.id for i in items] == ["r1", "r2"]
    assert items[0].gold_hadith_ids == ["hadith-api:bukhari:1", "hadeethenc:5"]
    assert items[1].is_negative
    assert items[1].image_path == str(tmp_path / "images" / "s.jpg")


@pytest.mark.parametrize(
    ("row", "error"),
    [
        ("r1,d,c,ar,exact,,text,,", "needs gold_hadith_ids"),
        ("r1,d,c,ar,not_hadith,hadith-api:x:1,text,,", "must have no gold"),
        ("r1,d,c,de,exact,hadith-api:x:1,text,,", "lang must be"),
        ("r1,d,c,ar,guess,hadith-api:x:1,text,,", "unknown match_type"),
        ("r1,d,c,ar,exact,bukhari 1,text,,", "is not a hadith key"),
        ("r1,d,c,ar,exact,hadith-api:x:1,,,", "exactly one of"),
        ("r1,d,c,ar,exact,hadith-api:x:1,,missing.jpg,", "not found"),
    ],
)
def test_bad_labels_are_reported(tmp_path: Path, row: str, error: str) -> None:
    with pytest.raises(LabelError, match=error):
        read_labels(_csv(tmp_path, row))


def test_results_hold_numbers_only(tmp_path: Path) -> None:
    secret = "رسالة خاصة جدا"
    labels = _csv(
        tmp_path,
        f"r1,2026-12-21,whatsapp,ar,exact,hadith-api:bukhari:1,{secret},,",
        f"r2,2026-12-21,whatsapp,ar,not_in_corpus,,{secret} ٢,,",
    )

    def fake_scorer(items: list, threads: int) -> list[Scored]:  # type: ignore[type-arg]
        out = []
        for it in items:
            o = ItemOutcome(
                it.id,
                it.match_type.value,
                it.lang,
                it.is_negative,
                set() if it.is_negative else {1},
            )
            o.segments = [SegmentOutcome("FOUND" if not it.is_negative else "NOT_FOUND", [1], [1])]
            out.append(Scored(o, image=False))
        return out

    out = tmp_path / "results"
    assert main(["--labels", str(labels), "--out", str(out)], scorer=fake_scorer) == 0
    files = sorted(out.iterdir())
    assert [f.suffix for f in files] == [".json", ".md"]
    for f in files:
        body = f.read_text(encoding="utf-8")
        assert secret not in body
        assert "r1" not in body.replace("recall@1", "")
        assert "hadith-api:bukhari:1" not in body
    data = json.loads(files[0].read_text(encoding="utf-8"))
    assert data["items"] == 2
    assert data["not_in_corpus_found"]["found"] == 0
    assert data["match_type"][MatchType.EXACT.value]["found_precision"] == 1.0
    assert "Reported separately" in render(data) or "reported separately" in render(data).lower()
