from hadith_check.schemas import Credit, HadithOut, TextOut
from hadith_check.search.details import MAX_HADITHS_PER_MATCH, order_for_display


def _text(source: str, lang: str, body: str) -> TextOut:
    return TextOut(
        lang=lang,  # type: ignore[arg-type]
        text=body,
        link=f"https://{source}/{lang}",
        credit=Credit(
            source=source, edition=f"{source}-{lang}", version="v1", license="x", url="u"
        ),
    )


def _h(key: str, collection: str, translation: str | None) -> HadithOut:
    source = key.split(":", 1)[0]
    lang = "tr"
    return HadithOut(
        key=key,
        source=source,
        collection=collection,
        collection_name=collection,
        number=key.rsplit(":", 1)[1],
        original=_text(source, "ar", "نص"),
        translation=_text(source, lang, translation) if translation else None,
    )


def test_hadith_api_comes_first_and_keeps_its_own_translation() -> None:
    he = _h("hadeethenc:1", "hadeethenc", "HadeethEnc çevirisi")
    ha = _h("hadith-api:muslim:5", "muslim", "hadith-api çevirisi")
    shown = order_for_display([(1, he), (2, ha)], "tr", matched=[1])
    assert [h.key for h in shown] == ["hadith-api:muslim:5", "hadeethenc:1"]
    assert shown[0].translation is not None
    assert shown[0].translation.credit.source == "hadith-api"


def test_a_hadith_api_copy_with_a_translation_is_preferred() -> None:
    nasai = _h("hadith-api:nasai:9", "nasai", None)  # no Turkish edition entry
    bukhari = _h("hadith-api:bukhari:3", "bukhari", "Buhari çevirisi")
    shown = order_for_display([(1, nasai), (2, bukhari)], "tr", matched=[1])
    assert shown[0].key == "hadith-api:bukhari:3"


def test_hadeethenc_translation_only_when_hadith_api_has_none() -> None:
    ha = _h("hadith-api:nasai:9", "nasai", None)
    he = _h("hadeethenc:7", "hadeethenc", "HadeethEnc çevirisi")
    shown = order_for_display([(1, ha), (2, he)], "tr")
    assert shown[0].key == "hadith-api:nasai:9"
    tr = shown[0].translation
    assert tr is not None
    assert tr.text == "HadeethEnc çevirisi"  # unchanged
    assert tr.credit.source == "hadeethenc"  # credited to HadeethEnc, with its version
    assert tr.link == "https://hadeethenc/tr"
    assert shown[1].key == "hadeethenc:7"


def test_hadeethenc_only_cluster_and_arabic_users() -> None:
    he = _h("hadeethenc:7", "hadeethenc", "HadeethEnc çevirisi")
    assert order_for_display([(1, he)], "tr")[0].translation is not None
    ha = _h("hadith-api:nasai:9", "nasai", None)
    assert order_for_display([(1, ha), (2, he)], "ar")[0].translation is None


def test_capped() -> None:
    many = [(n, _h(f"hadith-api:nasai:{n}", "nasai", "x")) for n in range(9)]
    assert len(order_for_display(many, "en")) == MAX_HADITHS_PER_MATCH
