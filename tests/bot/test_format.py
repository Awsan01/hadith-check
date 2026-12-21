import html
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
    OcrOut,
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


def _he_tr(text: str) -> TextOut:
    return TextOut(
        lang="tr",
        text=text,
        translator="HadeethEnc.com",
        link="https://hadeethenc.com/tr/browse/hadith/2962",
        credit=Credit(
            source="hadeethenc",
            edition="hadeethenc-tr",
            version="v1.71.0",
            license="HadeethEnc terms",
            url="https://h/tr",
        ),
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


def _found(
    h: HadithOut, *others: HadithOut, index: int = 0, similar: list[HadithOut] | None = None
) -> SegmentOut:
    return SegmentOut(
        index=index,
        status="FOUND",
        matches=[
            MatchOut(
                cluster_id=1,
                hadiths=[h, *others],
                dense=0.9,
                lexical=0.9,
                similar=similar or [],
            )
        ],
    )


def _closest(*hs: HadithOut, index: int = 0) -> SegmentOut:
    return SegmentOut(
        index=index,
        status="CLOSEST",
        matches=[
            MatchOut(cluster_id=n, hadiths=[h], dense=0.7, lexical=0.4)
            for n, h in enumerate(hs, start=1)
        ],
    )


@pytest.mark.parametrize("lang", LANGS)
@pytest.mark.parametrize(
    "seg",
    [_found(_ha()), _closest(_ha()), SegmentOut(index=0, status="NOT_FOUND")],
)
def test_every_reply_is_one_message_with_safety_line(lang: str, seg: SegmentOut) -> None:
    i = I18n(lang)
    reply = format_check(_resp(seg), i)
    assert tg_len(reply.text) <= MAX_MESSAGE
    assert reply.text.rstrip().endswith(html.escape(i.t("safety.not_fatwa"), quote=False))
    if seg.status == "NOT_FOUND":
        assert html.escape(i.t("safety.not_found"), quote=False) in reply.text
    else:
        assert i.t("safety.not_found") not in reply.text
    assert reply.shares == (share_data(seg),)


@pytest.mark.parametrize("lang", LANGS)
def test_found_shows_verbatim_text_grades_credits(lang: str) -> None:
    i = I18n(lang)
    text = format_check(_resp(_found(_ha())), i).text
    assert "حَدَّثَنَا مُسَدَّدٌ &lt;نص&gt; &amp; قال" in text  # verbatim, HTML-escaped
    assert "• Al-Albani: Sahih" in text
    assert "• Zubair Ali Zai: Daif" in text  # differing gradings are both shown
    assert i.t("credit.hadith_api", edition="ara-abudawud") in text
    assert i.t("credit.hadith_api", edition="tur-abudawud") in text
    assert html.escape(i.t("label.translator_unknown"), quote=False) in text
    assert 'href="https://cdn/ara-abudawud/2.json"' in text
    assert i.collection("abudawud", "") in text


def test_no_grade_label_without_grades() -> None:
    i = I18n("en")
    text = format_check(_resp(_found(_ha(grades=False, collection="bukhari"))), i).text
    assert i.t("label.grades") not in text


def test_long_hadith_api_text_is_trimmed_with_link() -> None:
    i = I18n("en")
    long_text = " ".join(["كلمة"] * 800)
    text = format_check(_resp(_found(_ha(text=long_text))), i).text
    assert "…" in text
    assert i.t("label.text_truncated") in text
    assert i.t("label.full_text") in text
    assert long_text not in text
    assert text.count("كلمة") < TRIM_CHARS


def test_hadeethenc_text_fits_and_is_shown_whole_with_credit_and_link() -> None:
    i = I18n("tr")
    words = [f"ك{n}" for n in range(300)]
    text = format_check(_resp(_found(_he(" ".join(words)))), i).text
    assert re.findall(r"ك\d+", text) == words  # every word, in order
    assert i.t("credit.hadeethenc", edition="hadeethenc-ar", version="v1.8.0") in text
    assert html.escape(i.t("label.full_entry"), quote=False) in text
    assert 'href="https://hadeethenc.com/ar/browse/hadith/2962"' in text
    assert "متفق عليه" in text


@pytest.mark.parametrize("n_words", [1500, 3000])
def test_too_long_hadeethenc_text_is_linked_never_cut(n_words: int) -> None:
    i = I18n("tr")
    words = [f"ك{n}" for n in range(n_words)]
    reply = format_check(_resp(_found(_he(" ".join(words)))), i)
    assert tg_len(reply.text) <= MAX_MESSAGE
    shown = re.findall(r"ك\d+", reply.text)
    assert shown in ([], words)  # all of it or none of it, never a part
    assert shown == []
    assert html.escape(i.t("label.text_link_only"), quote=False) in reply.text
    assert i.t("credit.hadeethenc", edition="hadeethenc-ar", version="v1.8.0") in reply.text
    assert 'href="https://hadeethenc.com/ar/browse/hadith/2962"' in reply.text


def test_hadeethenc_translation_fallback_is_credited_with_version_and_entry_link() -> None:
    i = I18n("tr")
    h = _ha(translation=False).model_copy(update={"translation": _he_tr("Abdullah b. Mes'ud…")})
    text = format_check(_resp(_found(h)), i).text
    assert "Abdullah b. Mes&#x27;ud…" in text or "Abdullah b. Mes'ud…" in text
    assert i.t("credit.hadeethenc", edition="hadeethenc-tr", version="v1.71.0") in text
    assert i.t("label.translator", translator="HadeethEnc.com") in text
    assert 'href="https://hadeethenc.com/tr/browse/hadith/2962"' in text


def test_also_in_keeps_each_collections_grades() -> None:
    i = I18n("en")
    other = _ha(key="hadith-api:tirmidhi:7", collection="tirmidhi")
    text = format_check(_resp(_found(_ha(), other)), i).text
    assert i.t("label.also_in") in text
    assert "Jami&#x27; at-Tirmidhi" in text or "Jami' at-Tirmidhi" in text
    assert "Al-Albani: Sahih; Zubair Ali Zai: Daif" in text


@pytest.mark.parametrize("lang", LANGS)
def test_similar_wording_is_listed_never_as_the_same_text(lang: str) -> None:
    i = I18n(lang)
    twin = _ha(key="hadith-api:bukhari:1", collection="bukhari", grades=False)
    text = format_check(_resp(_found(_ha(), similar=[twin])), i).text
    assert html.escape(i.t("label.similar_wording"), quote=False) in text
    assert html.escape(i.t("label.also_in"), quote=False) not in text  # not "same text"
    assert i.collection("bukhari", "") in text
    assert 'href="https://cdn/ara-abudawud/2.json"' in text
    assert i.t("label.number", number="1") in text


def test_long_lists_are_capped_with_a_count() -> None:
    i = I18n("en")
    others = [_ha(key=f"hadith-api:nasai:{n}", collection="nasai") for n in range(10)]
    text = format_check(_resp(_found(_ha(), similar=others)), i).text
    assert i.t("label.and_more", n=4) in text


def test_multi_segment_is_one_message_with_a_share_per_segment() -> None:
    i = I18n("ar")
    reply = format_check(_resp(_found(_ha(), index=0), SegmentOut(index=1, status="NOT_FOUND")), i)
    assert reply.shares == ("sh:f:hadith-api:abudawud:2", "sh:n")
    assert i.t("status.part", n=1, total=2) in reply.text
    assert i.t("status.part", n=2, total=2) in reply.text


def test_worst_case_still_fits_one_message() -> None:
    i = I18n("en")
    long_ar = " ".join(["كلمة"] * 3000)
    big = _ha(text=long_ar).model_copy(update={"translation": _he_tr(" ".join(["kelime"] * 3000))})
    many = [_ha(key=f"hadith-api:nasai:{n}", collection="nasai") for n in range(8)]
    segs = [
        _found(big, *many, index=0, similar=many),
        _closest(big, big, big, index=1),
        _closest(big, big, big, index=2),
        _found(_he(long_ar), index=3, similar=many),
        SegmentOut(index=4, status="NOT_FOUND"),
    ]
    reply = format_check(_resp(*segs), i)
    assert tg_len(reply.text) <= MAX_MESSAGE
    assert len(reply.shares) == 5
    assert html.escape(i.t("safety.not_found"), quote=False) in reply.text
    assert reply.text.rstrip().endswith(html.escape(i.t("safety.not_fatwa"), quote=False))
    assert "kelime kelime" not in reply.text  # the HadeethEnc translation is linked, not cut


def _ocr(text: str, low: bool = False) -> OcrOut:
    return OcrOut(
        text=text, confidence=40.0 if low else 90.0, engine="t", langs="ara", low_confidence=low
    )


def test_ocr_text_is_shown_in_the_same_message() -> None:
    i = I18n("en")
    resp = _resp(_found(_ha()))
    resp.ocr = _ocr("إنما الأعمال بالنيات")
    reply = format_check(resp, i)
    assert i.t("ocr.read") in reply.text
    assert "إنما الأعمال بالنيات" in reply.text
    assert i.t("status.found") in reply.text


@pytest.mark.parametrize("lang", LANGS)
def test_low_ocr_confidence_shows_text_and_asks_for_text(lang: str) -> None:
    i = I18n(lang)
    resp = _resp()
    resp.ocr = _ocr("انما الاعمال بالنبات", low=True)
    reply = format_check(resp, i)
    assert "انما الاعمال بالنبات" in reply.text
    assert html.escape(i.t("ocr.low_confidence"), quote=False) in reply.text
    assert i.t("status.not_found") not in reply.text  # no answer from a misreading
    assert reply.shares == ()
    assert html.escape(i.t("safety.not_fatwa"), quote=False) in reply.text


def test_unreadable_image() -> None:
    i = I18n("en")
    resp = _resp()
    resp.ocr = _ocr("  ")
    reply = format_check(resp, i)
    assert i.t("ocr.no_text") in reply.text
    assert reply.shares == ()


def test_share_data() -> None:
    assert share_data(SegmentOut(index=0, status="CLOSEST")) == "sh:c"
    assert share_data(SegmentOut(index=0, status="NOT_FOUND")) == "sh:n"


@pytest.mark.parametrize("lang", LANGS)
def test_share_messages_are_sourced_and_safe(lang: str) -> None:
    i = I18n(lang)
    found = format_share("f", _ha(), i, "CheckHadithBot")
    assert "@CheckHadithBot" in found
    assert "Al-Albani: Sahih" in found
    assert "https://cdn/tur-abudawud/2.json" in found
    assert i.t("safety.not_fatwa") in found
    nf = format_share("n", None, i, "CheckHadithBot")
    assert i.t("share.not_found", bot="CheckHadithBot") in nf
    assert i.t("safety.not_fatwa") in nf
    assert i.t("share.closest", bot="CheckHadithBot") in format_share(
        "c", None, i, "CheckHadithBot"
    )
