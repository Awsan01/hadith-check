from pathlib import Path

import pytest

from hadith_check.evaluation.datasets import EvalItem, MatchType, read_jsonl
from hadith_check.evaluation.ocr_eval import build_ocr_items, cer, ensure_images
from hadith_check.evaluation.render import FONTS, drawable

ROOT = Path(__file__).resolve().parents[2]


def test_cer_on_normalized_text() -> None:
    assert cer("إِنَّمَا الأَعْمَالُ", "انما الاعمال") == 0.0  # diacritics/alef ignored
    assert cer("abcd", "abxd") == pytest.approx(0.25)
    assert cer("", "") == 0.0
    assert cer("", "x") == 1.0


def test_drawable_drops_only_what_normalization_ignores() -> None:
    noto = FONTS["ar"]["noto-naskh"]
    assert drawable('قال: "نعم"\u200f', noto) == "قال: نعم"
    assert drawable("The Prophet (ﷺ) said", FONTS["latin"]["dejavu"]) == "The Prophet () said"
    with pytest.raises(ValueError, match="cannot draw"):
        drawable("بسم", FONTS["latin"]["noto-serif"])


def test_build_ocr_items_records_specs_and_skips_noisy_types() -> None:
    src = [
        EvalItem(f"t{i}", "ar", MatchType.PARTIAL, [f"hadith-api:x:{i}"], "نص الحديث هنا")
        for i in range(5)
    ] + [EvalItem("r1", "ar", MatchType.REWORDED, ["hadith-api:x:9"], "نص فيه اخطاء")]
    items = build_ocr_items(src)
    assert len(items) == 5
    assert all(it.match_type is MatchType.OCR for it in items)
    assert all("font=" in it.notes for it in items)
    assert all(it.image_path and it.image_path.endswith(".jpg") for it in items)


def test_committed_ocr_set_renders_deterministically(tmp_path: Path) -> None:
    items = read_jsonl(ROOT / "eval" / "datasets" / "ocr_test.jsonl")
    assert len(items) == 240
    sample = items[:2]
    assert ensure_images(sample, tmp_path) == 2
    first = (tmp_path / (sample[0].image_path or "")).read_bytes()
    (tmp_path / (sample[0].image_path or "")).unlink()
    ensure_images(sample, tmp_path)
    assert (tmp_path / (sample[0].image_path or "")).read_bytes() == first
