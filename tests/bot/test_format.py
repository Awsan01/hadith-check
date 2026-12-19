import re

import pytest

from hadith_check.bot.format import (
    MAX_MESSAGE,
    TRIM_CHARS,
    format_check,
    format_share,
    share_data,
    tg_len,
)
from hadith_check.bot.i18n import LANGS, I18n
from hadith_check.schemas import (
    CheckResponse,
    Credit,
    GradeOut,
    HadithOut,
    MatchOut,
    SegmentOut,
    TextOut,
)

HA_CREDIT = Credit(
    source="hadith-api",
    edition="ara-abudawud",
    version="df57907",
    license="Unlicense",
    url="https://x/ara.json",
)


def _ha(
    key: str = "hadith-api:abudawud:2",
    text: str = "حَدَّثَنَا مُسَدَّدٌ <نص> & قال",
    grades: bool = True,
    translation: bool = True,
    collection: str = "abudawud",
) -> HadithOut:
    return HadithOut(
        key=key,
        source="hadith-api",
        collection=collection,
        collection_name="Sunan Abu Dawud",
        number=key.rsplit(":", 1)[1],
        original=TextOut(
            lang="ar", text=text, link="https://cdn/ara-abudawud/2.json", credit=HA_CREDIT
        ),
        translation=TextOut(
            lang="tr",
            text="Cabir'den rivayet edildiğine göre…",
            translator=None,
            link="https://cdn/tur-abudawud/2.json",
            credit=Credit(
                source="hadith-api",
                edition="tur-abudawud",
                version="df57907",
                license="Unlicense",
                url="https://x/tur.json",
            ),
        )
        if translation
        else None,
        grades=[
            GradeOut(
                grader="Al-Albani",
                grade="Sahih",
                source="hadith-api",
                edition="ara-abudawud",
                version="v",
            ),
            GradeOut(
                grader="Zubair Ali Zai",
                grade="Daif",
                source="hadith-api",
                edition="ara-abudawud",
                version="v",
            ),
        ]
        if grades
        else [],
    )


def _he(text: str) -> HadithOut:
    cr = Credit(
        source="hadeethenc",
        edition="hadeethenc-ar",
        version="v1.8.0",
        license="HadeethEnc terms",
        url="https://h",
    )
    return HadithOut(
        key="hadeethenc:2962",
        source="hadeethenc",
        collection="hadeethenc",
        collection_name="HadeethEnc",
        number="2962",
        original=TextOut(
            lang="ar",
            text=text,
            takhrij="متفق عليه",
            link="https://hadeethenc.com/ar/browse/hadith/2962",
            credit=cr,
        ),
        grades=[
            GradeOut(
                grader="HadeethEnc.com",
                grade="صحيح",
                source="hadeethenc",
                edition="hadeethenc-ar",
                version="v1.8.0",
            )
        ],
    )


def _resp(*segs: SegmentOut) -> CheckResponse:
    return CheckResponse(segments=list(segs), model="m", elapsed_ms=1.0)


def _found(h: HadithOut, *others: HadithOut, index: int = 0) -> SegmentOut:
    return SegmentOut(
        index=index,
        status="FOUND",
        matches=[MatchOut(cluster_id=1, hadiths=[h, *others], dense=0.9, lexical=0.9)],
    )


def _all_text(replies: list) -> str:  # type: ignore[type-arg]
    return "\n".join(r.text for r in replies)


@pytest.mark.parametrize("lang", LANGS)
@pytest.mark.parametrize(
    "seg",
    [
        _found(_ha()),
        SegmentOut(
            index=0,
            status="CLOSEST",
            matches=[MatchOut(cluster_id=1, hadiths=[_ha()], dense=0.7, lexical=0.4)],
        ),
        SegmentOut(index=0, status="NOT_FOUND"),
    ],
)
def test_every_reply_has_safety_line(lang: str, seg: SegmentOut) -> None:
    i = I18n(lang)
    replies = format_check(_resp(seg), i)
    text = _all_text(replies)
    assert i.t("safety.not_fatwa") in text
    if seg.status == "NOT_FOUND":
        assert i.t("safety.not_found") in text
    else:
        assert i.t("safety.not_found") not in text
    assert replies[-1].share is not None


@pytest.mark.parametrize("lang", LANGS)
def test_found_shows_verbatim_text_grades_credits(lang: str) -> None:
    i = I18n(lang)
    text = _all_text(format_check(_resp(_found(_ha())), i))
    assert "حَدَّثَنَا مُسَدَّدٌ &lt;نص&gt; &amp; قال" in text  # verbatim, HTML-escaped
    assert "• Al-Albani: Sahih" in text
    assert "• Zubair Ali Zai: Daif" in text  # differing gradings are both shown
    assert i.t("credit.hadith_api", edition="ara-abudawud") in text
    assert i.t("credit.hadith_api", edition="tur-abudawud") in text
    assert i.t("label.translator_unknown") in text
    assert 'href="https://cdn/ara-abudawud/2.json"' in text
    assert i.collection("abudawud", "") in text


def test_no_grade_label_without_grades() -> None:
    i = I18n("en")
    text = _all_text(format_check(_resp(_found(_ha(grades=False, collection="bukhari"))), i))
    assert i.t("label.grades") not in text


def test_long_hadith_api_text_is_trimmed_with_link() -> None:
    i = I18n("en")
    long_text = " ".join(["كلمة"] * 800)
    text = _all_text(format_check(_resp(_found(_ha(text=long_text))), i))
    assert "…" in text
    assert i.t("label.text_truncated") in text
    assert i.t("label.full_text") in text
    assert long_text not in text
    assert text.count("كلمة") < TRIM_CHARS


def test_hadeethenc_text_never_trimmed_even_when_very_long() -> None:
    i = I18n("tr")
    words = [f"ك{n}" for n in range(3000)]
    long_text = " ".join(words)
    replies = format_check(_resp(_found(_he(long_text))), i)
    assert len(replies) > 1
    joined = " ".join(r.text for r in replies)
    found_words = re.findall(r"ك\d+", joined)
    assert found_words == words  # every word, in order, nothing dropped
    assert i.t("label.continued") in replies[1].text
    assert all(tg_len(r.text) <= MAX_MESSAGE for r in replies)
    assert i.t("credit.hadeethenc", edition="hadeethenc-ar", version="v1.8.0") in joined
    assert "متفق عليه" in joined


def test_also_in_keeps_each_collections_grades() -> None:
    i = I18n("en")
    other = _ha(key="hadith-api:tirmidhi:7", collection="tirmidhi")
    text = _all_text(format_check(_resp(_found(_ha(), other)), i))
    assert i.t("label.also_in") in text
    assert "Jami&#x27; at-Tirmidhi" in text or "Jami' at-Tirmidhi" in text
    assert "Al-Albani: Sahih; Zubair Ali Zai: Daif" in text


def test_multi_segment_parts_and_share_per_segment() -> None:
    i = I18n("ar")
    replies = format_check(
        _resp(_found(_ha(), index=0), SegmentOut(index=1, status="NOT_FOUND")), i
    )
    shares = [r.share for r in replies if r.share]
    assert shares == ["sh:f:hadith-api:abudawud:2", "sh:n"]
    assert i.t("status.part", n=1, total=2) in replies[0].text


def test_share_data() -> None:
    assert share_data(SegmentOut(index=0, status="CLOSEST")) == "sh:c"
    assert share_data(SegmentOut(index=0, status="NOT_FOUND")) == "sh:n"


@pytest.mark.parametrize("lang", LANGS)
def test_share_messages_are_sourced_and_safe(lang: str) -> None:
    i = I18n(lang)
    found = format_share("f", _ha(), i, "hadithcheck")
    assert "@hadithcheck" in found
    assert "Al-Albani: Sahih" in found
    assert "https://cdn/tur-abudawud/2.json" in found
    assert i.t("safety.not_fatwa") in found
    nf = format_share("n", None, i, "hadithcheck")
    assert i.t("share.not_found", bot="hadithcheck") in nf
    assert i.t("safety.not_fatwa") in nf
    assert i.t("share.closest", bot="hadithcheck") in format_share("c", None, i, "hadithcheck")
