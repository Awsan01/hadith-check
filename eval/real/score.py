"""Score the hand-labelled real messages: ``uv run python eval/real/score.py``.

Same as ``make eval-real``. Reads eval/real/private/messages.csv (git-ignored) and
writes aggregate numbers only to eval/real/results/. ``--check`` validates the labels.
"""

import sys

from hadith_check.evaluation.real import main

if __name__ == "__main__":
    sys.exit(main())
