"""Check whether HadeethEnc has published newer versions than the pinned ones.

HadeethEnc's terms ask republishers to update to the latest version. Exit codes:
0 every pinned version is the latest; 1 an update is available (re-run
scripts/pin_hadeethenc.py, then follow docs/RUNBOOK.md, "Rebuild the index");
2 the check itself failed (network error or a page this script does not recognise).
The scheduled workflow (.github/workflows/data-updates.yml) opens an issue on 1.
"""

from __future__ import annotations

import re
import sys
import urllib.error
import urllib.request

from hadith_check.ingest.download import _USER_AGENT
from hadith_check.ingest.manifest import load_manifest

_FILE_RE = re.compile(r"HadeethEnc\.com_([a-z]{2,3})-v(\d+\.\d+\.\d+)\.csv$")
_NEW_RE = re.compile(r"new version \(v(\d+\.\d+\.\d+)\)", re.IGNORECASE)

UP_TO_DATE, UPDATE, FAILED = 0, 1, 2


def status(page: str) -> tuple[int, str | None]:
    """Read HadeethEnc's version check page: (status, newer version if stated)."""
    new = _NEW_RE.search(page)
    if new:
        return UPDATE, f"v{new.group(1)}"
    if "up to date" in page:
        return UP_TO_DATE, None
    if "new version" in page.lower():
        return UPDATE, None
    return FAILED, None


def main() -> int:
    worst = UP_TO_DATE
    for f in load_manifest("hadeethenc").files:
        m = _FILE_RE.search(f.path)
        if m is None:
            continue
        lang, ver = m.groups()
        url = f"https://hadeethenc.com/en/check/{lang}/v{ver}"
        req = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:  # noqa: S310
                page = resp.read().decode("utf-8", "replace")
        except (urllib.error.URLError, TimeoutError) as exc:
            print(f"- {lang} v{ver}: CHECK FAILED ({exc})")
            worst = max(worst, FAILED)
            continue
        code, new = status(page)
        if code == UP_TO_DATE:
            print(f"- {lang} v{ver}: up to date")
        elif code == UPDATE:
            print(f"- {lang} v{ver}: UPDATE AVAILABLE {new or '(version not stated)'}")
        else:
            print(f"- {lang} v{ver}: CHECK FAILED (unrecognised page at {url})")
        worst = max(worst, code)
    return worst


if __name__ == "__main__":
    sys.exit(main())
