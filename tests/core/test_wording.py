import pytest

from hadith_check.core.normalize import normalize
from hadith_check.core.wording import MIN_WORDS, wording_similarity

# Normalized Arabic, as stored in hadith_texts.matn_search.
NIYYAT = normalize("إنما الأعمال بالنيات وإنما لكل امرئ ما نوى فمن كانت هجرته إلى دنيا يصيبها")
NIYYAT_ALT = normalize("إنما الأعمال بالنية وإنما لامرئ ما نوى فمن كانت هجرته إلى دنيا يصيبها")
SAWM = normalize("من صام رمضان إيمانا واحتسابا غفر له ما تقدم من ذنبه")
QIYAM = normalize("من قام رمضان إيمانا واحتسابا غفر له ما تقدم من ذنبه")


def test_identical_texts_score_one() -> None:
    assert wording_similarity(NIYYAT, NIYYAT) == pytest.approx(1.0)


def test_small_wording_differences_score_high_but_below_one() -> None:
    sim = wording_similarity(NIYYAT, NIYYAT_ALT)
    assert 0.8 < sim < 1.0


def test_one_word_in_a_short_text_is_a_real_difference() -> None:
    # 10 of 11 words shared: high, but measurably below identical. Whether such a pair is
    # grouped depends on the calibrated cut-off; the label is only "similar wording".
    assert wording_similarity(SAWM, QIYAM) == pytest.approx(20 / 22)


def test_symmetric() -> None:
    assert wording_similarity(NIYYAT, NIYYAT_ALT) == wording_similarity(NIYYAT_ALT, NIYYAT)


def test_a_fragment_of_a_longer_text_scores_low() -> None:
    long_text = " ".join([NIYYAT, SAWM, QIYAM, NIYYAT_ALT])
    assert wording_similarity(NIYYAT, long_text) < 0.5


def test_short_or_empty_texts_score_zero() -> None:
    short = " ".join(["كلمة"] * (MIN_WORDS - 1))
    assert wording_similarity(short, short) == 0.0
    assert wording_similarity("", NIYYAT) == 0.0


def test_unrelated_texts_short_circuit_to_zero() -> None:
    other = normalize("اتقوا النار ولو بشق تمرة فمن لم يجد فبكلمة طيبة")
    assert wording_similarity(NIYYAT, other) == 0.0
