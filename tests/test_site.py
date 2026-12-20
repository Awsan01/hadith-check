import importlib.util
from html.parser import HTMLParser
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parents[1]


def _builder() -> ModuleType:
    spec = importlib.util.spec_from_file_location("build_site", ROOT / "scripts" / "build_site.py")
    assert spec is not None
    assert spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_site_is_up_to_date() -> None:
    for rel, content in _builder().render_all().items():
        assert (ROOT / "site" / rel).read_text(encoding="utf-8") == content, (
            "run: uv run python scripts/build_site.py"
        )


def test_every_language_has_the_same_strings() -> None:
    t = _builder().T
    assert set(t["en"]) == set(t["tr"]) == set(t["ar"])


def test_arabic_page_is_rtl_and_pages_carry_safety_line() -> None:
    b = _builder()
    ar = b.page("ar")
    assert '<html lang="ar" dir="rtl">' in ar
    for lang, needle in (("ar", "وليست فتوى"), ("tr", "fetva değildir"), ("en", "not a fatwa")):
        assert needle in b.page(lang)


def test_example_is_verbatim_from_the_data() -> None:
    import html
    import json

    b = _builder()
    data = json.loads(
        (ROOT / "tests/fixtures/hadith-api/editions/ara-abudawud.json").read_text("utf-8")
    )
    text = next(h["text"] for h in data["hadiths"] if h["hadithnumber"] == 2)
    assert html.escape(text, quote=False) in b.page("en")


def test_html_is_well_formed() -> None:
    class Checker(HTMLParser):
        void = frozenset({"meta", "link", "br", "img", "input"})

        def __init__(self) -> None:
            super().__init__()
            self.stack: list[str] = []

        def handle_starttag(self, tag: str, attrs: object) -> None:
            if tag not in self.void:
                self.stack.append(tag)

        def handle_endtag(self, tag: str) -> None:
            assert self.stack, f"unexpected </{tag}>"
            assert self.stack.pop() == tag, f"mismatched </{tag}>"

    for content in _builder().render_all().values():
        c = Checker()
        c.feed(content)
        assert c.stack == []
