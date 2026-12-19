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

- **FOUND**: the top candidate has lexical similarity ≥ `found_lexical`, or dense
  similarity ≥ `found_dense` with a margin ≥ `found_margin` over the next candidate.
- **CLOSEST**: no clear match, but candidates above `closest_dense` / `closest_lexical`;
  up to three are shown and the user is asked to compare.
- **NOT_FOUND**: otherwise. The reply says the text was not found *in the collections we
  search*, which never means "fabricated".

Thresholds are calibrated on the dev set (`evaluation/calibrate.py`) for FOUND precision
≥ 0.97, above the 0.95 release gate, and stored in
`src/hadith_check/search/thresholds.json`. The test set is never used for calibration.

## Index build

`make index` = `index-encode` (resumable `.npz` shards keyed by hadith key, edition and
chunk, so not tied to database ids) + `index-import` (COPY into `text_chunks`, then
rebuild the HNSW indexes). `notebooks/build_index_kaggle.ipynb` produces the same shards
on a free Kaggle GPU; the server then only downloads and imports them.

## Models

| model | license | use |
|---|---|---|
| `BAAI/bge-m3` @ `5617a9f6` | MIT | dense + sparse embeddings (CPU at query time) |
| `BAAI/bge-reranker-v2-m3` | Apache-2.0 | optional reranker, off by default (M7) |
