"""Synthetic evaluation sets built from the corpus itself.

Queries are made only from hadith-api texts (Unlicense). HadeethEnc texts are never
modified into queries, because its terms forbid altering its content; HadeethEnc stays
in the index, so its entries can still be retrieved.

Splits are made per cluster (identical matn across collections), so dev and test never
share a hadith. A small share of clusters is held out: at evaluation time they are
excluded from retrieval, and queries built from them are ``not_in_corpus`` negatives.
Held-out clusters are chosen among those whose text is not in the corpus under another
number, in either direction (``evaluation.isolation``), so that a correct system has
nothing to find for them. The committed sets were drawn with a one-way check; the
evaluation applies the two-way check to them (eval/reports/README.md, entry 13).
"""

from __future__ import annotations

import hashlib
import random
from collections import defaultdict
from dataclasses import dataclass, field

from sqlalchemy import Engine, text

from hadith_check.core.isnad import split_isnad_matn
from hadith_check.evaluation.datasets import EvalItem, MatchType
from hadith_check.evaluation.noise import drop_words, strip_diacritics, swap_words, truncate, typos

__all__ = [
    "Corpus",
    "GenConfig",
    "Hadith",
    "dev_extra_negatives",
    "generate",
    "load_corpus",
    "split_of",
]

MIN_WORDS = 6


@dataclass(slots=True)
class Hadith:
    key: str
    cluster_id: int
    cluster_rep: str  # smallest hadith key of the cluster: stable across databases
    matn_ar: str  # verbatim Arabic matn (diacritics kept)
    translations: dict[str, str] = field(default_factory=dict)  # lang -> verbatim matn


@dataclass(slots=True)
class Corpus:
    hadiths: list[Hadith]


@dataclass(frozen=True, slots=True)
class GenConfig:
    seed: int = 20261219
    dev_share: float = 0.30
    heldout_share: float = 0.05
    # items per match type in the dev set; the test set gets ``test_factor`` times more
    per_type: dict[str, int] = field(
        default_factory=lambda: {
            "exact": 80,
            "partial": 120,
            "reworded": 120,
            "merged": 50,
            "translated_tr": 80,
            "translated_en": 80,
            "not_in_corpus_ar": 50,
            "not_in_corpus_tr": 20,
            "not_in_corpus_en": 20,
        }
    )
    test_factor: float = 2.0


def split_of(cluster_rep: str, cfg: GenConfig) -> str:
    h = int(hashlib.sha256(f"{cfg.seed}:{cluster_rep}".encode()).hexdigest()[:8], 16) / 2**32
    if h < cfg.heldout_share:
        return "heldout"
    return "dev" if h < cfg.heldout_share + cfg.dev_share else "test"


def load_corpus(engine: Engine) -> Corpus:
    sql = text(
        """
        SELECT h.key, h.cluster_id, t.lang, t.role, t.text,
               min(h2.key) OVER (PARTITION BY h.cluster_id) AS rep
        FROM hadiths h
        JOIN hadith_texts t ON t.hadith_id = h.id
        JOIN hadiths h2 ON h2.cluster_id = h.cluster_id
        WHERE t.source = 'hadith-api' AND t.role IN ('original', 'translation')
        """
    )
    by_key: dict[str, Hadith] = {}
    with engine.connect() as conn:
        seen: set[tuple[str, str]] = set()
        for key, cid, lang, role, txt, rep in conn.execute(sql):
            if (key, lang) in seen:
                continue
            seen.add((key, lang))
            h = by_key.setdefault(key, Hadith(key, int(cid), rep, ""))
            matn = split_isnad_matn(txt).matn
            if role == "original":
                h.matn_ar = matn
            else:
                h.translations[lang] = matn
    hadiths = sorted(
        (h for h in by_key.values() if len(h.matn_ar.split()) >= MIN_WORDS), key=lambda h: h.key
    )
    return Corpus(hadiths)


def _isolated(engine: Engine, candidates: list[Hadith], limit: int) -> list[Hadith]:
    """Keep held-out candidates whose text no other cluster holds (two-way check)."""
    from hadith_check.evaluation.isolation import check_key

    out: list[Hadith] = []
    for h in candidates:
        if check_key(engine, h.key).isolated:
            out.append(h)
        if len(out) >= limit:
            break
    return out


def _partial(t: str, rng: random.Random) -> tuple[str, str]:
    q = truncate(t, rng, 0.4, 0.8)
    if rng.random() < 0.5:
        return strip_diacritics(q), "truncate(0.4-0.8)+strip_diacritics"
    return q, "truncate(0.4-0.8)"


def _reworded(t: str, rng: random.Random) -> tuple[str, str]:
    q = strip_diacritics(truncate(t, rng, 0.6, 1.0))
    q = drop_words(q, rng, 0.1)
    q = swap_words(q, rng, 1)
    q = typos(q, rng, 0.04)
    return q, "truncate(0.6-1.0)+strip_diacritics+drop(0.1)+swap(1)+typos(0.04)"


@dataclass(slots=True)
class _Builder:
    split: str
    counts: dict[str, int]
    items: list[EvalItem] = field(default_factory=list)

    def n(self, name: str) -> int:
        return self.counts.get(name, 0)

    def add(self, golds: list[Hadith], mt: MatchType, lang: str, q: str, notes: str) -> None:
        self.items.append(
            EvalItem(
                id=f"{self.split}-{len(self.items):05d}",
                lang=lang,
                match_type=mt,
                gold_hadith_ids=[h.key for h in golds],
                input_text=q,
                notes=notes,
            )
        )


def generate(
    engine: Engine, corpus: Corpus, cfg: GenConfig
) -> tuple[dict[str, list[EvalItem]], list[str]]:
    """Return ({'dev': items, 'test': items}, held-out hadith keys)."""
    rng = random.Random(cfg.seed)
    pools: dict[str, list[Hadith]] = defaultdict(list)
    cluster_seen: dict[str, set[int]] = defaultdict(set)
    for h in corpus.hadiths:
        split = split_of(h.cluster_rep, cfg)
        # One query source per cluster, so duplicates do not inflate a split.
        if h.cluster_id in cluster_seen[split]:
            continue
        cluster_seen[split].add(h.cluster_id)
        pools[split].append(h)

    heldout_pool = list(pools["heldout"])
    rng.shuffle(heldout_pool)
    n_neg = sum(v for k, v in cfg.per_type.items() if k.startswith("not_in_corpus"))
    need = round(n_neg * (1 + cfg.test_factor)) + 20
    heldout = _isolated(engine, heldout_pool, need)
    heldout_keys = sorted(
        h.key for h in corpus.hadiths if h.cluster_id in {x.cluster_id for x in heldout}
    )
    rng.shuffle(heldout)
    neg_dev, neg_test = heldout[: len(heldout) // 3], heldout[len(heldout) // 3 :]

    out: dict[str, list[EvalItem]] = {}
    for split, factor, negs in (("dev", 1.0, neg_dev), ("test", cfg.test_factor, neg_test)):
        pool = list(pools[split])
        rng.shuffle(pool)
        b = _Builder(split, {k: round(v * factor) for k, v in cfg.per_type.items()})
        it = iter(pool)
        for _ in range(b.n("exact")):
            h = next(it)
            b.add([h], MatchType.EXACT, "ar", h.matn_ar, "verbatim matn")
        for _ in range(b.n("partial")):
            h = next(it)
            q, ops = _partial(h.matn_ar, rng)
            b.add([h], MatchType.PARTIAL, "ar", q, ops)
        for _ in range(b.n("reworded")):
            h = next(it)
            q, ops = _reworded(h.matn_ar, rng)
            b.add([h], MatchType.REWORDED, "ar", q, ops)
        for _ in range(b.n("merged")):
            ha, hb = next(it), next(it)
            qa, _ = _partial(ha.matn_ar, rng)
            qb, _ = _partial(hb.matn_ar, rng)
            sep = rng.choice(["\n\n", " "])
            b.add(
                [ha, hb],
                MatchType.MERGED,
                "ar",
                qa + sep + qb,
                f"two partial matns joined by {sep!r}",
            )
        for lang in ("tr", "en"):
            made = 0
            while made < b.n(f"translated_{lang}"):
                h = next(it)
                tr_text = h.translations.get(lang, "")
                if len(tr_text.split()) < MIN_WORDS:
                    continue
                q = truncate(tr_text, rng, 0.5, 1.0)
                b.add(
                    [h],
                    MatchType.TRANSLATED,
                    lang,
                    q,
                    f"published {lang} translation, truncate(0.5-1.0)",
                )
                made += 1
        neg_it = iter(negs)
        for lang in ("ar", "tr", "en"):
            made = 0
            while made < b.n(f"not_in_corpus_{lang}"):
                neg = next(neg_it, None)
                if neg is None:
                    break
                src = neg.matn_ar if lang == "ar" else neg.translations.get(lang, "")
                if len(src.split()) < MIN_WORDS:
                    continue
                q = truncate(src, rng, 0.6, 1.0)
                b.add(
                    [],
                    MatchType.NOT_IN_CORPUS,
                    lang,
                    q,
                    f"held-out hadith {neg.key}; truncate(0.6-1.0)",
                )
                made += 1
        out[split] = b.items
    return out, heldout_keys


EXTRA_NEG_LANGS = ("ar", "ar", "ar", "ar", "ar", "tr", "tr", "en", "en")  # as not_in_corpus


def dev_extra_negatives(
    engine: Engine,
    corpus: Corpus,
    used_clusters: set[int],
    heldout_clusters: set[int],
    target: int = 350,
    seed: int = 20261222,
    batch: int = 200,
) -> list[EvalItem]:
    """More not-in-corpus negatives for calibration (dev only): hadiths of the dev split
    that no dev or test item uses, whose text no other searchable text contains or covers
    (``evaluation.isolation``). Each query is built like a not_in_corpus item (a 60-100%
    truncation of the Arabic matn or of a published translation) and is searched with its
    own source removed. Languages follow the not_in_corpus mix (5 ar : 2 tr : 2 en)."""
    from hadith_check.evaluation.isolation import check_keys

    cfg = GenConfig()
    rng = random.Random(seed)
    seen: set[int] = set()
    pool: list[Hadith] = []
    for h in corpus.hadiths:
        if split_of(h.cluster_rep, cfg) != "dev" or h.cluster_id in used_clusters:
            continue
        if h.cluster_id in seen:
            continue
        seen.add(h.cluster_id)
        pool.append(h)
    rng.shuffle(pool)
    out: list[EvalItem] = []
    for start in range(0, len(pool), batch):
        part = pool[start : start + batch]
        verdicts = check_keys(engine, [h.key for h in part], heldout_clusters)
        for h in part:
            if not verdicts[h.key].isolated:
                continue
            lang = EXTRA_NEG_LANGS[len(out) % len(EXTRA_NEG_LANGS)]
            src = h.matn_ar if lang == "ar" else h.translations.get(lang, "")
            if len(src.split()) < MIN_WORDS:
                lang, src = "ar", h.matn_ar
            out.append(
                EvalItem(
                    id=f"devx-{len(out):04d}",
                    lang=lang,
                    match_type=MatchType.LEAVE_OUT,
                    input_text=truncate(src, rng, 0.6, 1.0),
                    notes=f"dev-split hadith {h.key} searched without it; truncate(0.6-1.0)",
                )
            )
            if len(out) >= target:
                return out
        print(f"[extra negatives] {len(out)} from {start + len(part)} candidates", flush=True)
    return out
