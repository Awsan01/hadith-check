import importlib.util
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parents[1]


def _script() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "check_updates", ROOT / "scripts" / "check_hadeethenc_updates.py"
    )
    assert spec is not None
    assert spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_reads_hadeethenc_check_pages() -> None:
    m = _script()
    assert m.status("The verion '1.71.0' of the translation 'tr' is up to date ✓") == (0, None)
    assert m.status("There is a new version (v1.72.0) of the translation") == (1, "v1.72.0")
    assert m.status("A New Version is available") == (1, None)
    assert m.status("<html>Service unavailable</html>") == (2, None)  # never "up to date"
