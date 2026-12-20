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
5. **OCR on rendered screenshots**, `2026-12-20-ocr.md` (240 images, installed decision
   model, no separate tuning): image p95 latency **2.1 s** (gate 8 s, passes);
   Recall@5 0.92, FOUND precision 0.953, coverage 0.71. Character error rate is near zero
   for Turkish and English, and median 0.14 for Arabic; classical Arabic fonts with full
   diacritics (Amiri, KacstOne) are the weak spot (CER about 0.45). A stronger Arabic OCR
   engine behind the existing interface is the next OCR improvement.
6. **Variant-aware decision** (experiment, not adopted), `2026-12-20-variants-strict.md`
   and `2026-12-20-variants-lenient.md`. Many hadiths are in several collections with
   slightly different wording; these form separate clusters, so the decision sees them
   as competing answers and famous hadiths such as Bukhari 1 come out CLOSEST rather
   than FOUND. The experiment flags such variants among the top candidates (Arabic matn
   contained in the other almost word for word, either way) and ignores them when
   computing margins and ties. With strict calibration labels: FOUND precision 0.954
   (lenient 0.969), coverage 0.78. With lenient labels (variants count as correct):
   strict 0.941, which fails the gate as currently defined. Famous hadiths still came
   out CLOSEST, because the strict labels treat another collection's copy as a wrong
   answer. Whether the FOUND gate should count the same hadith in another collection as
   correct is a policy question for the owner (`docs/RELIGIOUS_REVIEW.md`, Q9). Until
   then the decision of row 3 stays installed and variant detection is off
   (`VARIANT_AWARE=false`).
7. **OCR script choice fix**, `2026-12-20-ocr.md` (re-run). The full-stack smoke test
   showed that a short English line was read with the Arabic model: Tesseract's script
   detection gives up on short texts, and the Arabic model turns Latin text into
   Arabic-looking letters. Such images are now read with both model sets, and the Latin
   reading wins only when its confidence is at least 20 points higher. The margin was
   chosen on the 52 images of this OCR set whose script detection was inconclusive
   (0 wrong choices at 20, 4 at 0); it is therefore not an unbiased estimate, and a
   separate OCR dev set is future work. Result: same quality as row 5 (Recall@5 0.92,
   FOUND precision 0.953), image p95 2.8 s.
8. **Load test**, `2026-12-20-load.md`: full compose stack, 4 concurrent clients for
   2 minutes. Text only: about 2.1 checks per second, no errors, p95 2.8 s including
   queueing. With 20% screenshots: no errors, text p95 3.2 s, image p95 3.6 s.
9. **Reranker** (bge-reranker-v2-m3, optional, M7). The full run was stopped after the
   reranker proved to take several seconds per query on CPU; it was measured instead
   on a random sample of 60 dev items (single-hadith types, 2 threads): Recall@1
   0.933 to 0.767, Recall@5 0.983 to 0.950, p50 latency 0.6 s to 13.8 s, p95 1.0 s to
   15.7 s. It hurts both quality and latency here, so `RERANKER_ENABLED` stays off; any
   future use needs a GPU and a passage choice better suited to the cross-encoder.
