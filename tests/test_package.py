import pytest

import hadith_check


def test_version_is_set() -> None:
    assert hadith_check.__version__


def test_m7_features_are_off_for_v0_1(monkeypatch: pytest.MonkeyPatch) -> None:
    """v0.1 ships with every M7 experiment off (docs/PLAN.md), whatever .env says."""
    from pathlib import Path

    from hadith_check.config import Settings

    for name in ("SPLIT_MERGED", "RERANKER_ENABLED"):
        monkeypatch.delenv(name, raising=False)
    s = Settings(_env_file=None)  # type: ignore[call-arg]
    assert s.split_merged is False
    assert s.reranker_enabled is False
    root = Path(__file__).resolve().parents[1]
    for example in (root / ".env.example", root / "deploy" / ".env.example"):
        text = example.read_text(encoding="utf-8").lower()
        for flag in ("split_merged=true", "reranker_enabled=true", "dorar_enabled=true"):
            assert flag not in text, f"{example.name} enables {flag}"
