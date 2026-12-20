# Evaluation report — 2026-12-20

Commit `c20154b` · model `BAAI/bge-m3@5617a9f6` · corpus 40094 hadiths,
146849 texts, 128197 indexed chunks.

Test set: 1280 items. Dev set (calibration only): 640
items. Held-out hadiths (excluded from retrieval, used as not-in-corpus negatives):
295.

Environment: 4 visible CPUs (x86_64),
model inference limited to 2 threads to approximate the
2 vCPU latency gate; PostgreSQL ran on the same machine. Peak RSS of the evaluation
process: 922 MB.

Segmentation: paragraphs, lists and quotes.

## Release gates (v0.1)

| gate | value | target | result |
|---|---|---|---|
| recall@5_ar_exact_partial | 0.955 | ≥ 0.900 | PASS |
| found_precision | 0.949 | ≥ 0.950 | FAIL |
| latency_p95_text_ms | 1301 | ≤ 3000 | PASS |

## Test set — overall

| set | items | recall@1 | recall@5 | recall@5_lenient | recall@10 | mrr | found_precision | found_precision_lenient | coverage | closest_rate | not_found_accuracy | latency_p50_ms | latency_p95_ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| all | 1280 | 0.811 | 0.941 | 0.943 | 0.968 | 0.870 | 0.949 | 0.952 | 0.496 | 0.502 | 0.636 | 490 | 1301 |

## By match type

| match_type | items | recall@1 | recall@5 | recall@5_lenient | recall@10 | mrr | found_precision | found_precision_lenient | coverage | closest_rate | not_found_accuracy | latency_p50_ms | latency_p95_ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| exact | 160 | 0.863 | 0.963 | 0.963 | 0.988 | 0.882 | 0.935 | 0.935 | 0.662 | 0.338 | – | 515 | 1168 |
| merged | 100 | 0.540 | 0.760 | 0.765 | 0.810 | 0.792 | 0.884 | 0.884 | 0.340 | 0.660 | – | 834 | 1584 |
| not_hadith | 40 | – | – | – | – | – | – | – | – | – | 1.000 | 286 | 361 |
| not_in_corpus | 180 | – | – | – | – | – | 0.000 | 0.000 | – | – | 0.556 | 510 | 1171 |
| partial | 240 | 0.796 | 0.950 | 0.950 | 0.983 | 0.857 | 0.971 | 0.990 | 0.429 | 0.571 | – | 519 | 1195 |
| reworded | 240 | 0.771 | 0.946 | 0.954 | 0.979 | 0.844 | 0.980 | 0.980 | 0.425 | 0.567 | – | 505 | 986 |
| translated | 320 | 0.912 | 0.975 | 0.975 | 0.988 | 0.917 | 1.000 | 1.000 | 0.566 | 0.434 | – | 377 | 1247 |

## By language

| lang | items | recall@1 | recall@5 | recall@5_lenient | recall@10 | mrr | found_precision | found_precision_lenient | coverage | closest_rate | not_found_accuracy | latency_p50_ms | latency_p95_ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| ar | 853 | 0.768 | 0.926 | 0.929 | 0.959 | 0.849 | 0.939 | 0.944 | 0.466 | 0.531 | 0.664 | 532 | 1332 |
| en | 214 | 0.900 | 0.969 | 0.969 | 0.988 | 0.904 | 0.952 | 0.952 | 0.619 | 0.381 | 0.630 | 351 | 1012 |
| tr | 213 | 0.925 | 0.981 | 0.981 | 0.988 | 0.929 | 0.988 | 0.988 | 0.512 | 0.487 | 0.585 | 415 | 1360 |

Metric definitions are in `src/hadith_check/evaluation/metrics.py`. Recall and MRR are
computed on positive items only; NOT_FOUND accuracy on negative items only; FOUND
precision over every FOUND segment.

## Decision (calibrated on dev)

Threshold rule: FOUND when lexical >= 1.01, or dense >=
0.84 with a dense margin >= 0.02; CLOSEST when dense >=
0.809 or lexical >= 0.532. Calibrated on dev for FOUND
precision >= 0.97 (reached 0.972 with
246 correct FOUND segments).

## Latency by stage (ms, per segment)

| stage | p50 | p95 |
|---|---|---|
| encode | 173 | 365 |
| dense | 16 | 20 |
| sparse | 29 | 40 |
| lexical | 211 | 552 |
| total | 446 | 892 |

## Method and limitations

- Synthetic queries are built from hadith-api texts only (HadeethEnc's terms forbid
  modifying its texts), with seeded noise: truncation, dropped and swapped words, letter
  confusions and removed diacritics. "reworded" here means surface noise, not a real
  paraphrase; real paraphrases need the hand-labelled set (planned).
- "translated" queries are published translations from the corpus, so their exact text
  is indexed; this measures matching of forwarded translations, not machine-translated
  or paraphrased ones.
- Gold labels are compared at cluster level (identical normalized matn). A near-variant
  of the gold hadith in another collection counts as wrong in the strict columns, which
  makes them conservative. The "lenient" columns also accept clusters whose Arabic matn
  contains the gold matn almost word for word (trigram word similarity >= 0.9), i.e.
  the same hadith through another chain or collection. Gates use the strict columns.
- Negatives: hand-written everyday messages (not_hadith) and held-out hadiths with no
  near-duplicate in the corpus (not_in_corpus).
- Not yet covered: misattributed and variant forwards, real forwards (OCR has its own
  report).
- Every report, including those of earlier decision rules, is kept in `eval/reports/`;
  the history and the reasons for each change are in `eval/reports/README.md`.
