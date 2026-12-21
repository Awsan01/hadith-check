import importlib.util
from pathlib import Path

import pytest

from hadith_check.bot.i18n import LANGS, I18n, lang_from_telegram, placeholders

ROOT = Path(__file__).resolve().parents[2]


def test_every_language_has_every_key() -> None:
    reference = I18n.keys("en")
    for lang in LANGS:
        missing = reference - I18n.keys(lang)
        extra = I18n.keys(lang) - reference
        assert not missing, f"{lang} is missing {sorted(missing)}"
        assert not extra, f"{lang} has unknown keys {sorted(extra)}"


@pytest.mark.parametrize("lang", LANGS)
def test_values_non_empty_and_placeholders_match(lang: str) -> None:
    en = I18n.raw("en")
    for k, v in I18n.raw(lang).items():
        assert v.strip(), f"{lang}:{k} is empty"
        assert placeholders(v) == placeholders(en[k]), f"{lang}:{k} placeholders differ"


def test_safety_lines_present_in_all_languages() -> None:
    assert "not a fatwa" in I18n("en").t("safety.not_fatwa")
    assert "fetva değildir" in I18n("tr").t("safety.not_fatwa")
    assert "ليست فتوى" in I18n("ar").t("safety.not_fatwa")
    assert "does not mean the hadith is fabricated" in I18n("en").t("safety.not_found")
    assert "uydurma olduğu anlamına gelmez" in I18n("tr").t("safety.not_found")
    assert "لا يعني أن الحديث موضوع" in I18n("ar").t("safety.not_found")


@pytest.mark.parametrize(
    ("code", "lang"), [("tr", "tr"), ("ar-EG", "ar"), ("en-US", "en"), ("de", "en"), (None, "en")]
)
def test_lang_from_telegram(code: str | None, lang: str) -> None:
    assert lang_from_telegram(code) == lang


def test_formatting_and_fallbacks() -> None:
    assert I18n("tr").t("label.number", number="5") == "Hadis no. 5"
    assert I18n("fr").lang == "en"
    assert I18n("ar").collection("bukhari", "x") == "صحيح البخاري"
    assert I18n("en").collection("unknown", "As given") == "As given"


def test_review_doc_is_up_to_date() -> None:
    spec = importlib.util.spec_from_file_location(
        "i18n_review", ROOT / "scripts" / "i18n_review.py"
    )
    assert spec is not None
    assert spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    doc = (ROOT / "docs" / "I18N_REVIEW.md").read_text(encoding="utf-8")
    assert doc == mod.render(), "run: uv run python scripts/i18n_review.py"


@pytest.mark.parametrize(
    ("lang", "beta", "not_fatwa"),
    [
        ("en", "beta", "not a fatwa"),
        ("tr", "beta", "fetva değildir"),
        ("ar", "تجريبي", "ليست فتوى"),
    ],
)
def test_bot_profile_texts_fit_telegram_and_say_beta_not_fatwa(
    lang: str, beta: str, not_fatwa: str
) -> None:
    i = I18n(lang)
    description, about = i.t("bot.description"), i.t("bot.short_description")
    assert len(description) <= 512  # Telegram: shown before the user presses Start
    assert len(about) <= 120  # Telegram: the profile's "about" text
    for text in (description, about):
        assert beta in text.lower()
        assert not_fatwa in text
