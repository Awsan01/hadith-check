"""Find where a message stops matching its best hadith (for messages that paste several
hadiths into one paragraph).

Given the normalized query tokens and the vocabulary of the top-ranked hadith, find a
cut that leaves one side well covered by that hadith and the other side poorly covered.
The poorly covered side is then searched on its own. Pure function: no I/O.
"""

from __future__ import annotations

from dataclasses import dataclass

__all__ = ["Split", "find_split"]

MIN_PART_WORDS = 8
MIN_COVERED = 0.7  # share of the matched side's tokens found in the top hadith
MAX_UNCOVERED = 0.45  # share of the other side's tokens found in the top hadith


@dataclass(frozen=True, slots=True)
class Split:
    matched: list[str]  # tokens explained by the top hadith
    rest: list[str]  # tokens to search separately
    cut: int  # index in the token list where the parts meet
    rest_first: bool  # True if the unexplained part comes before the matched one


def _ratio(flags: list[bool]) -> float:
    return sum(flags) / len(flags) if flags else 0.0


def find_split(
    tokens: list[str],
    vocabulary: set[str],
    min_words: int = MIN_PART_WORDS,
    min_covered: float = MIN_COVERED,
    max_uncovered: float = MAX_UNCOVERED,
) -> Split | None:
    """Best single cut between a covered part and an uncovered part, or ``None``."""
    n = len(tokens)
    if n < 2 * min_words:
        return None
    covered = [t in vocabulary for t in tokens]
    best: tuple[float, int, bool] | None = None
    for cut in range(min_words, n - min_words + 1):
        left, right = _ratio(covered[:cut]), _ratio(covered[cut:])
        # matched part first, unexplained part after (or the reverse)
        for rest_first, (m, r) in ((False, (left, right)), (True, (right, left))):
            if m >= min_covered and r <= max_uncovered:
                gap = m - r
                if best is None or gap > best[0]:
                    best = (gap, cut, rest_first)
    if best is None:
        return None
    _, cut, rest_first = best
    first, second = tokens[:cut], tokens[cut:]
    if rest_first:
        return Split(matched=second, rest=first, cut=cut, rest_first=True)
    return Split(matched=first, rest=second, cut=cut, rest_first=False)
