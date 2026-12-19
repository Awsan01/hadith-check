import pytest

from hadith_check.core.normalize import base_fold, normalize, skeleton_with_offsets


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        # diacritics and tatweel
        ("إِنَّمَا الْأَعْمَالُ بِالنِّيَّاتِ", "انما الاعمال بالنيات"),
        ("رســول", "رسول"),
        # alef forms
        ("أ إ آ ٱ ا", "ا ا ا ا ا"),
        # ى → ي and ة → ه
        ("على الصلاة", "علي الصلاه"),
        # hamza carriers and bare hamza
        ("مؤمن قائم شيء", "مومن قايم شي"),
        # Arabic-Indic and Extended Arabic-Indic digits
        ("١٢٣ ۴۵۶", "123 456"),
        # punctuation and RLM marks
        ("قال: «نعم»، ‏.‏", "قال نعم"),
    ],
)
def test_arabic_rules(raw: str, expected: str) -> None:
    assert normalize(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "قال النبي ﷺ نعم",
        "قال النبي صلى الله عليه وسلم نعم",
        "قال النبي صَلَّى اللَّهُ عَلَيْهِ وَسَلَّمَ نعم",
        "قال النبي (صلى الله عليه وآله وسلم) نعم",
    ],
)
def test_prophet_honorific_removed(raw: str) -> None:
    assert normalize(raw) == "قال النبي نعم"


def test_companion_honorifics_removed() -> None:
    assert normalize("عن عمر رضي الله عنه وعن عائشة رضي الله عنها") == "عن عمر وعن عايشه"


def test_latin_folding_and_honorifics() -> None:
    assert normalize("The Prophet (ﷺ) said (peace be upon him)") == "the prophet said"
    assert normalize("Nebi (s.a.v.) İSTEDİĞİ şey") == "nebi istedigi sey"
    assert normalize("Peygamber Sallallahu aleyhi ve sellem dedi") == "peygamber dedi"


def test_ambiguous_abbreviation_kept_outside_brackets() -> None:
    # "saw" is a verb unless it is a bracketed honorific.
    assert normalize("I saw him (saw)") == "i saw him"


def test_idempotent() -> None:
    once = normalize("حَدَّثَنَا الْحُمَيْدِيُّ ﷺ (r.a.) İstanbul")
    assert normalize(once) == once


def test_base_fold_keeps_punctuation() -> None:
    assert base_fold("قَالَ:") == "قال:"


def test_skeleton_offsets_map_to_original() -> None:
    text = "قَالَ: نَعَمْ"
    skel, offsets = skeleton_with_offsets(text)
    assert skel == "قال: نعم"
    assert len(offsets) == len(skel)
    i = skel.index("نعم")
    assert text[offsets[i] :].startswith("نَ")


def test_skeleton_expands_ligature() -> None:
    skel, offsets = skeleton_with_offsets("النبي ﷺ")
    assert "صلي الله عليه وسلم" in skel
    assert offsets[-1] == len("النبي ﷺ") - 1
