import pytest

from hadith_check.core.models import Lang
from hadith_check.core.text import chunk_words, detect_lang, embedding_text, is_arabic


@pytest.mark.parametrize(
    ("text", "lang"),
    [
        ("إنما الأعمال بالنيات", Lang.AR),
        ("قال رسول الله ﷺ (Bukhari 1)", Lang.AR),
        ("Ameller niyetlere göredir", Lang.TR),
        ("Kim Allah ve ahiret gününe inanıyorsa", Lang.TR),
        ("Actions are judged by intentions", Lang.EN),
        ("The Prophet said whoever believes in Allah", Lang.EN),
        ("Allah ve Resulullah dedi ki", Lang.TR),
    ],
)
def test_detect_lang(text: str, lang: Lang) -> None:
    assert detect_lang(text) is lang


def test_is_arabic_needs_arabic_letters() -> None:
    assert not is_arabic("12345 !!!")
    assert is_arabic("نعم")


def test_embedding_text_normalizes_arabic_only() -> None:
    assert embedding_text("إِنَّمَا الأَعْمَالُ ﷺ") == "انما الاعمال"
    assert embedding_text("The  Prophet (ﷺ)\nsaid") == "The Prophet (ﷺ) said"


def test_short_text_single_chunk() -> None:
    chunks = chunk_words("a b c", max_words=5, stride=3)
    assert [(c.no, c.text) for c in chunks] == [(0, "a b c")]


def test_long_text_overlapping_windows_cover_everything() -> None:
    words = [f"w{i}" for i in range(23)]
    chunks = chunk_words(" ".join(words), max_words=10, stride=7)
    assert [c.no for c in chunks] == [0, 1, 2]
    assert chunks[0].text.split()[0] == "w0"
    assert chunks[1].text.split()[0] == "w7"
    assert chunks[-1].text.split()[-1] == "w22"
    covered = {w for c in chunks for w in c.text.split()}
    assert covered == set(words)


def test_chunk_rejects_bad_stride() -> None:
    with pytest.raises(ValueError, match="stride"):
        chunk_words("a b", max_words=3, stride=4)
