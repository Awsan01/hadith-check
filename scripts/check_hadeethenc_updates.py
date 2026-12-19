"""Check whether HadeethEnc has published newer versions than the pinned ones.

HadeethEnc's terms ask republishers to update to the latest version. Exit code 1 means
an update is available: re-run scripts/pin_hadeethenc.py, then make ingest.
"""

from __future__ import annotations

import re
import sys
import urllib.request

from hadith_check.ingest.download import _USER_AGENT
from hadith_check.ingest.manifest import load_manifest

_FILE_RE = re.compile(r"HadeethEnc\.com_([a-z]{2,3})-v(\d+\.\d+\.\d+)\.csv$")


def main() -> int:
    outdated = 0
    for f in load_manifest("hadeethenc").files:
        m = _FILE_RE.search(f.path)
        if m is None:
            continue
        lang, ver = m.groups()
        url = f"https://hadeethenc.com/en/check/{lang}/v{ver}"
        req = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
        with urllib.request.urlopen(req, timeout=60) as resp:  # noqa: S310
            page = resp.read().decode("utf-8", "replace")
        if "up to date" in page:
            print(f"{lang} v{ver}: up to date")
        else:
            new = re.search(r"new version \(v(\d+\.\d+\.\d+)\)", page)
            print(f"{lang} v{ver}: UPDATE AVAILABLE {('v' + new.group(1)) if new else ''}")
            outdated += 1
    return 1 if outdated else 0


if __name__ == "__main__":
    sys.exit(main())
