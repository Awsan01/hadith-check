# Evaluation reports

Each run of `make eval` writes `<date>[-variant].md` and `.json` here. Reports are
never deleted, so earlier results stay comparable. This log records what changed
between runs and why, which matters for the paper.

## Test-set discipline

- Thresholds and decision models are fitted on the **dev** set only.
- The **test** set is scored with the result. When a design changes after a test result
  has been seen, the change is logged below and the earlier report is kept.

## 2026-12-20

Corpus: 40,094 hadiths, 146,849 texts; index: bge-m3 @ `5617a9f6`, 128,197 chunks.
Datasets: 640 dev and 1,280 test items (synthetic, see `eval/datasets/`), 295 held-out
hadiths as not-in-corpus negatives.

1. **Retrieval fixes before the first full run** (no test-set involvement): the sparse
   HNSW index returned wrong neighbours, so it was replaced with an exact scan
   (migration 0004); full-corpus trigram retrieval was too slow for Latin-script
   queries, so trigram scores are now computed on the texts found by the embeddings,
   plus an independent trigram retrieval for Arabic.
2. **Threshold rule**, `2026-12-20-threshold-rule.md`: FOUND precision **0.949**, missing
   the 0.95 gate. Coverage 0.50, NOT_FOUND accuracy 0.64. Calibration had to disable the
   lexical rule entirely: lexical similarity saturates at 1.0 whenever a short quote
   appears in several hadiths, so a single threshold cannot separate one match from many.
3. **Logistic decision**, `2026-12-20.md` (current): a 9-feature logistic model of
   "the top candidate is right" (scores, margins over the next candidate, agreement of
   the three signals, lexical ties), designed and tuned with 5-fold cross-validation on
   **dev only**; the test set was then scored once. Result: FOUND precision **0.958**,
   coverage **0.79**, NOT_FOUND accuracy **0.87**; all three gates pass. On dev
   (out-of-fold) the model produced 425 correct FOUND answers at precision 0.97, against
   246 for the threshold rule.
4. **Splitting of pasted hadiths** (M7), `2026-12-20-split.md`, with its own decision
   model fitted on dev. Merged messages improve (Recall@5 0.76 to 0.81, coverage 0.66 to
   0.75, FOUND precision 0.956 to 0.973), but NOT_FOUND accuracy on texts that are not in
   the corpus drops from 0.844 to 0.778 and p95 latency rises from 1.3 s to 1.6 s.
   Because an honest "not found" matters more than covering pasted messages, splitting
   stays **off by default** (`SPLIT_MERGED=false`); the decision model of row 3 is the
   one installed.
