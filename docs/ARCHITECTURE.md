# Architecture

Hadith Check is a search engine over verified hadith collections. It retrieves; it never
generates. No language model writes, completes, translates or "corrects" anything in the
answer path. The only neural model used is an *embedding* model (bge-m3): it turns text
into vectors so that similar texts can be found. Its output is never shown to users.

```
message ──► segment ──► per segment: normalize ─┬─► dense search   (pgvector HNSW, cosine)
                                                 ├─► sparse search  (pgvector sparsevec, inner product)
                                                 └─► trigram search (pg_trgm word similarity)
                          RRF fusion at cluster level ──► calibrated decision ──► reply
                                                        FOUND / CLOSEST / NOT_FOUND
```

## Data model

- `collections`, `hadiths`: one row per hadith as numbered by its source
  (`hadith-api:bukhari:1`, `hadeethenc:2962`).
- `hadith_texts`: every text verbatim (Arabic with diacritics, Arabic without diacritics,
  published translations), plus internal search fields: `search_text`, `matn`
  (a verbatim slice), `matn_search` (normalized matn) and `split_method`. Every row
  carries its provenance: source, edition, version, license, URL, upstream id and
  retrieval date.
- `grades`: verbatim (grader, grade) pairs with provenance. Never merged.
- `text_chunks`: bge-m3 dense (1024-d) and sparse (250,002-d) vectors per chunk of each
  indexed text, tagged with the model revision.
- **Clusters**: hadiths whose normalized Arabic matn is identical (for example the
  same text in two collections, or a HadeethEnc entry and its hadith-api source) share
  `hadiths.cluster_id`. Retrieval and decisions work on clusters, so duplicates support
  each other instead of competing. Replies still show every collection separately, each
  with its own number and grades.

## Text preparation (same for corpus and queries)

1. **Normalization** (`core/normalize.py`), for search fields only: diacritics and
   tatweel removed, alef/hamza/ya/ta marbuta unified, digits converted, punctuation and
   honorific formulas removed, Latin text case- and accent-folded.
2. **isnad/matn split** (`core/isnad.py`): a heuristic on a diacritic-free skeleton
   that is mapped back to the original, so the matn is a verbatim slice. Forwards rarely
   include the chain, so the matn is what gets indexed.
3. **Embedding text** (`core/text.py`): normalized Arabic; Turkish and English as
   written. Texts over 160 words are split into overlapping 160-word windows (stride
   120).

## Retrieval (`search/retriever.py`)

Three independent rankings, each up to 50 hits:

| signal | index | strength |
|---|---|---|
| dense | HNSW on `text_chunks.dense` (cosine) | meaning, cross-lingual matches, paraphrase |
| sparse | HNSW on `text_chunks.sparse` (inner product) | exact rare words, names |
| trigram | GIN `gin_trgm_ops` on `hadith_texts.matn_search` (`<%` word similarity) | typos, partial quotes, spelling variants |

Hits are folded into clusters and fused with Reciprocal Rank Fusion (k = 60). Each
candidate keeps its best dense, sparse and lexical score for the decision.

## Decision (`core/decision.py`)

A logistic model (a linear formula over retrieval scores, margins and agreement; no
language model) estimates the probability that the top candidate is the right hadith.

- **Near-identical wording** (policy Q9, `core/wording.py`): candidates among the top 10
  whose Arabic matn is near-identical to the top one's (words in common, in the same
  order, counted against both texts, lower of both directions; cut-off `similar_min`)
  are grouped with it and do not count as competition.
- **FOUND**: probability ≥ `found_prob`. The reply shows the group's best-matching
  wording and lists the others as "similar wording also in", never as "the same
  hadith".
- **CLOSEST**: probability ≥ `closest_prob`; up to three *different* hadiths are shown
  and the user is asked to compare.
- **NOT_FOUND**: otherwise. The reply says the text was not found *in the collections we
  search*, which never means "fabricated".

Everything is calibrated on the dev set only (`evaluation/calibrate.py`,
`evaluation/run.py`) and stored in `src/hadith_check/search/thresholds.json`: the model
weights; `found_prob` for FOUND precision ≥ 0.97 (above the 0.95 gate) **and** FOUND on
at most 0.5% of not-in-corpus texts (half the 1% safety gate; the 517 dev negatives
include leave-gold-out queries, i.e. texts searched without their source, chosen with
the two-way check of `evaluation/isolation.py`); `closest_prob`; and `similar_min`, the
strictest cut-off that keeps nearly all of the best feasible coverage, averaged over 5
fold splits. One feature, `explained`, is the share of the message's words found in the
top hadith's own texts. The test set is never used for calibration.

## Replies (`bot/format.py`)

Every check is answered in **one** Telegram message. hadith-api texts may be shortened
with "…" and a link to the full text; HadeethEnc texts are shown whole or replaced by a
link to the entry, never cut (its terms forbid deletion), always credited with their
version. For Turkish and English users, hadith-api's translation is preferred; HadeethEnc's
translation is shown when it is the only one. Screenshots: the reply shows the text that
was read; when Tesseract's confidence is below the cut-off for that script (chosen on a
separate OCR dev set), the text is not searched and the user is asked to send it as
text.

## Index build

`make index` = `index-encode` (resumable `.npz` shards keyed by hadith key, edition and
chunk, so not tied to database ids) + `index-import` (COPY into `text_chunks`, then
rebuild the HNSW indexes). `notebooks/build_index_kaggle.ipynb` produces the same shards
on a free Kaggle GPU; the server then only downloads and imports them.

## Deployment (`deploy/compose.yaml`)

One multi-arch image (linux/amd64, linux/arm64; Ubuntu 24.04, Python 3.12, CPU-only
PyTorch, Tesseract ara/tur/eng; non-root uid 10001) runs every service:

| service | role | network |
|---|---|---|
| postgres | pgvector 0.8.1 on PostgreSQL 16, `en_US.UTF-8` locale | internal |
| redis | job queue, **no persistence** (`--save "" --appendonly no`) | internal |
| migrate | `alembic upgrade head` as the schema owner, then exits | internal |
| worker | arq worker: model + OCR; runs checks; offline (`HF_HUB_OFFLINE=1`) | internal |
| api | FastAPI: `/healthz`, `/readyz`, `/metrics`, `/v1/*`; enqueues checks | internal |
| bot | aiogram; long polling, or webhook behind Caddy when `DOMAIN` is set | internal + egress |
| caddy | HTTPS reverse proxy, profile `webhook` only | internal + egress |
| cli | one-off ingestion, model download, index import, profile `tools` | internal + egress |

Hardening: read-only root file systems, `/tmp` on tmpfs (OCR temp images stay in RAM),
`no-new-privileges`, all capabilities dropped, health checks and restart policies,
log rotation. The `internal` network has no internet access.

Database roles: the superuser only creates the extensions and two roles at first start
(`deploy/postgres/`). `hadith_owner` owns the schema (migrations, ingestion, index
import). `hadith_app`, used by the API and the worker, can only `SELECT`.

Observability: JSON logs without message content; `/healthz` (process up), `/readyz`
(index loaded and a worker heartbeat in Redis); `/metrics` (Prometheus): segments per
kind and status, requests per outcome, latency histogram. With long polling there is no
public URL to probe, so the API can ping an external uptime monitor (`HEARTBEAT_URL`,
for example a free healthchecks.io check) every 5 minutes while it is ready.

## Models

| model | license | use |
|---|---|---|
| `BAAI/bge-m3` @ `5617a9f6` | MIT | dense + sparse embeddings (CPU at query time) |
| `BAAI/bge-reranker-v2-m3` | Apache-2.0 | optional reranker, off by default (M7) |
