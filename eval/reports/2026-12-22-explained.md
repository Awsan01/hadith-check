# Evaluation report — 2026-12-22

Commit `e92e3a7` · model `BAAI/bge-m3@5617a9f6` · corpus 40094 hadiths,
146849 texts, 128197 indexed chunks.

Test set: 1280 items. Dev set (calibration only): 640
items. Held-out hadiths (excluded from retrieval, used as not-in-corpus negatives):
295.

Environment: 4 visible CPUs (x86_64),
model inference limited to 2 threads to approximate the
2 vCPU latency gate; PostgreSQL ran on the same machine. Peak RSS of the evaluation
process: 2345 MB.

Segmentation: paragraphs, lists and quotes.

## Release gates (v0.1)

| gate | value | target | result |
|---|---|---|---|
| recall@5_ar_exact_partial | 0.953 | ≥ 0.900 | PASS |
| found_precision | 0.998 | ≥ 0.950 | PASS |
| latency_p95_text_ms | 1550 | ≤ 3000 | PASS |
| not_in_corpus_found_rate | 0.003 | ≤ 0.010 | PASS |

## Not-in-corpus safety (gate: FOUND on at most 1%)

| set | texts | NOT_FOUND | FOUND | CLOSEST only | of those not NOT_FOUND |
|---|---|---|---|---|---|
| held-out hadiths | 135 | 110 | 1 (0.7%; 95% upper bound 4.1%) | 24 | 1 FOUND / 24 CLOSEST |
| leave-gold-out queries | 186 | 164 | 0 (0.0%; 95% upper bound 2.0%) | 22 | 0 FOUND / 22 CLOSEST |
| **all not-in-corpus texts (gate)** | 321 | 274 | 1 (0.3%; 95% upper bound 1.7%) | 46 | 1 FOUND / 46 CLOSEST |

A FOUND answer here would name a hadith the text does not come from; CLOSEST shows
possible matches and asks the user to compare.

Negatives must not be in the searchable corpus under another number. A source text
counts as not in the corpus only if no searchable text contains it **and** none covers
at least half of it (`evaluation/isolation.py`, applied the same way to dev and test).
Leave-gold-out sources passing the check: 271 of
1440. Held-out items set aside: 28 on dev,
45 on test:

| test item | held-out source | reason | other hadith |
|---|---|---|---|
| test-01061 | hadith-api:ibnmajah:1312 | covered by | hadith-api:ibnmajah:1313 |
| test-01070 | hadith-api:muslim:98 | covered by | hadith-api:muslim:4744 |
| test-01074 | hadith-api:muslim:2445 | covered by | hadith-api:muslim:5430 |
| test-01079 | hadith-api:muslim:2879 | covered by | hadith-api:muslim:2880 |
| test-01094 | hadith-api:bukhari:5116 | covered by | hadith-api:abudawud:2621 |
| test-01096 | hadith-api:muslim:3642 | covered by | hadith-api:nasai:4641 |
| test-01099 | hadith-api:tirmidhi:3594 | covered by | hadith-api:ibnmajah:2417 |
| test-01104 | hadith-api:abudawud:1753 | covered by | hadith-api:abudawud:3184 |
| test-01112 | hadith-api:tirmidhi:3482 | covered by | hadith-api:nasai:5470 |
| test-01114 | hadith-api:abudawud:3255 | covered by | hadith-api:muslim:4283 |
| test-01121 | hadith-api:bukhari:5935 | covered by | hadith-api:muslim:5567 |
| test-01122 | hadith-api:ibnmajah:3259 | covered by | hadith-api:muslim:468 |
| test-01126 | hadith-api:muslim:2528 | covered by | hadith-api:abudawud:138 |
| test-01127 | hadith-api:bukhari:6637 | covered by | hadith-api:bukhari:5221 |
| test-01129 | hadith-api:abudawud:482 | covered by | hadith-api:abudawud:138 |
| test-01132 | hadith-api:muslim:7082 | covered by | hadith-api:bukhari:6099 |
| test-01134 | hadith-api:ibnmajah:1952 | covered by | hadith-api:abudawud:5138 |
| test-01138 | hadith-api:abudawud:2180 | covered by | hadith-api:abudawud:3635 |
| test-01140 | hadith-api:muslim:2923 | covered by | hadith-api:muslim:2924 |
| test-01142 | hadith-api:tirmidhi:3942 | covered by | hadith-api:ibnmajah:3044 |
| test-01148 | hadith-api:muslim:6727 | covered by | hadith-api:ibnmajah:3191 |
| test-01150 | hadith-api:ibnmajah:2248 | covered by | hadith-api:nasai:5258 |
| test-01156 | hadith-api:nasai:2810 | covered by | hadith-api:muslim:2414 |
| test-01158 | hadith-api:muslim:6347 | covered by | hadith-api:muslim:6346 |
| test-01160 | hadith-api:bukhari:5919 | covered by | hadith-api:abudawud:611 |
| test-01163 | hadith-api:muslim:4858 | covered by | hadith-api:muslim:803 |
| test-01165 | hadith-api:muslim:621 | covered by | hadith-api:abudawud:1128 |
| test-01174 | hadith-api:bukhari:4943 | covered by | hadith-api:bukhari:5680 |
| test-01177 | hadith-api:bukhari:1714 | covered by | hadith-api:abudawud:1773 |
| test-01181 | hadith-api:bukhari:7258 | covered by | hadith-api:muslim:3807 |
| test-01182 | hadith-api:muslim:799 | covered by | hadith-api:muslim:1954 |
| test-01185 | hadith-api:muslim:6425 | covered by | hadith-api:bukhari:3807 |
| test-01187 | hadith-api:tirmidhi:1870 | covered by | hadith-api:abudawud:3699 |
| test-01194 | hadith-api:tirmidhi:461 | covered by | hadith-api:bukhari:995 |
| test-01195 | hadith-api:tirmidhi:1769 | covered by | hadith-api:ibnmajah:3620 |
| test-01197 | hadith-api:abudawud:377 | covered by | hadith-api:muslim:2077 |
| test-01198 | hadith-api:muslim:1059 | covered by | hadith-api:muslim:2414 |
| test-01200 | hadith-api:muslim:674 | covered by | hadith-api:abudawud:4026 |
| test-01203 | hadith-api:malik:939 | covered by | hadith-api:malik:822 |
| test-01215 | hadith-api:bukhari:770 | covered by | hadith-api:muslim:1018 |
| test-01222 | hadith-api:nasai:629 | covered by | hadith-api:abudawud:503 |
| test-01228 | hadith-api:nasai:5317 | covered by | hadith-api:abudawud:4718 |
| test-01229 | hadith-api:ibnmajah:3411 | covered by | hadith-api:abudawud:138 |
| test-01231 | hadith-api:abudawud:2294 | covered by | hadith-api:abudawud:393 |
| test-01236 | hadith-api:muslim:870 | covered by | hadith-api:muslim:3999 |


## Test set — overall

| set | items | recall@1 | recall@5 | recall@5_lenient | recall@10 | mrr | found_precision | found_precision_strict | found_precision_lenient | coverage | closest_rate | not_found_accuracy | latency_p50_ms | latency_p95_ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| all | 1235 | 0.808 | 0.941 | 0.944 | 0.968 | 0.868 | 0.998 | 0.992 | 0.998 | 0.571 | 0.330 | 0.857 | 597 | 1550 |

## By match type

| match_type | items | recall@1 | recall@5 | recall@5_lenient | recall@10 | mrr | found_precision | found_precision_strict | found_precision_lenient | coverage | closest_rate | not_found_accuracy | latency_p50_ms | latency_p95_ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| exact | 160 | 0.863 | 0.963 | 0.963 | 0.988 | 0.882 | 1.000 | 1.000 | 1.000 | 0.669 | 0.269 | – | 639 | 1467 |
| merged | 100 | 0.540 | 0.760 | 0.765 | 0.810 | 0.792 | 1.000 | 1.000 | 1.000 | 0.410 | 0.430 | – | 963 | 1844 |
| not_hadith | 40 | – | – | – | – | – | – | – | – | – | – | 1.000 | 340 | 428 |
| not_in_corpus | 135 | – | – | – | – | – | 0.000 | 0.000 | 0.000 | – | – | 0.815 | 629 | 1495 |
| partial | 240 | 0.787 | 0.946 | 0.950 | 0.983 | 0.853 | 1.000 | 0.985 | 1.000 | 0.537 | 0.358 | – | 638 | 1491 |
| reworded | 240 | 0.771 | 0.950 | 0.958 | 0.979 | 0.845 | 1.000 | 0.969 | 1.000 | 0.267 | 0.596 | – | 618 | 1275 |
| translated | 320 | 0.906 | 0.975 | 0.975 | 0.988 | 0.913 | 1.000 | 1.000 | 1.000 | 0.825 | 0.109 | – | 466 | 1503 |

## By language

| lang | items | recall@1 | recall@5 | recall@5_lenient | recall@10 | mrr | found_precision | found_precision_strict | found_precision_lenient | coverage | closest_rate | not_found_accuracy | latency_p50_ms | latency_p95_ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| ar | 829 | 0.765 | 0.926 | 0.930 | 0.959 | 0.848 | 0.997 | 0.986 | 0.997 | 0.461 | 0.426 | 0.888 | 653 | 1580 |
| en | 206 | 0.894 | 0.969 | 0.969 | 0.988 | 0.902 | 1.000 | 1.000 | 1.000 | 0.787 | 0.144 | 0.848 | 424 | 1269 |
| tr | 200 | 0.919 | 0.981 | 0.981 | 0.988 | 0.923 | 1.000 | 1.000 | 1.000 | 0.863 | 0.075 | 0.800 | 490 | 1565 |

Metric definitions are in `src/hadith_check/evaluation/metrics.py`. Recall and MRR are
computed on positive items only; NOT_FOUND accuracy on negative items only; FOUND
precision over every FOUND segment.

## Decision (calibrated on dev)

A logistic model estimates the probability that the top candidate is the
right hadith from retrieval features (`core/decision.py`); it is a linear formula, not a
language model. FOUND when p >= 0.9438, CLOSEST when p >= 0.1233.
Cut-offs were chosen on 5-fold out-of-fold probabilities on dev for
FOUND precision >= 0.97 (reached 0.993
with 295 correct FOUND segments; strict 0.990) and at most 0.5% of dev not-in-corpus texts with a FOUND answer (reached 0.39% of 517); the
CLOSEST cut-off keeps 90% of dev negatives at NOT_FOUND.

| feature | weight |
|---|---|
| dense | +0.903 |
| sparse | +0.373 |
| lexical | +7.504 |
| dense_margin | +0.715 |
| sparse_margin | +1.148 |
| lexical_margin | +5.217 |
| agree | +2.275 |
| lexical_ties | -0.774 |
| rrf_margin | -0.245 |
| similar | +0.532 |
| explained | -0.712 |
| bias | -7.818 |

## Near-identical wording (policy Q9)

Candidates whose Arabic matn is near-identical to the top match (`core/wording.py`:
shared words in the same order, 2·matched / (words in both), the lower of both
directions) are grouped with it: the reply shows the best-matching wording and lists
the others as "similar wording also in", never as "the same hadith". Different hadiths
are not grouped, so the decision stays CLOSEST when the top results differ.

The cut-off was chosen on dev only. For each value the decision model and its cut-offs
were refitted with 5 different random fold splits and the results averaged; a value is
feasible when the mean strict precision >= 0.96 and no split gives FOUND on more than
0.5% of dev not-in-corpus texts (precision >= 0.97 holds by construction). The installed
value is the strictest feasible one within 1% (of dev positive segments) of the most
correct FOUND answers.

| similar_min | correct FOUND (mean) | precision | strict | neg. FOUND (worst) | feasible | |
|---|---|---|---|---|---|---|
| none | 286.6 | 0.993 | 0.993 | 0.004 | yes |  |
| 0.98 | 285.0 | 0.993 | 0.993 | 0.004 | yes |  |
| 0.96 | 288.8 | 0.993 | 0.990 | 0.004 | yes |  |
| 0.94 | 285.0 | 0.993 | 0.990 | 0.004 | yes |  |
| 0.92 | 297.8 | 0.993 | 0.991 | 0.004 | yes |  |
| 0.9 | 307.4 | 0.994 | 0.988 | 0.004 | yes | **installed** |
| 0.88 | 307.6 | 0.994 | 0.989 | 0.004 | yes |  |
| 0.86 | 304.6 | 0.993 | 0.989 | 0.004 | yes |  |
| 0.84 | 283.2 | 0.993 | 0.985 | 0.004 | yes |  |
| 0.82 | 286.8 | 0.993 | 0.983 | 0.004 | yes |  |
| 0.8 | 140.4 | 0.986 | 0.982 | 0.004 | yes |  |

Test: 61 of 637 FOUND answers list a similar
wording; FOUND precision 0.998 (strict
0.992).

## Latency by stage (ms, per segment)

| stage | p50 | p95 |
|---|---|---|
| encode | 208 | 454 |
| dense | 13 | 16 |
| sparse | 41 | 52 |
| lexical | 254 | 714 |
| similar | 2 | 4 |
| total | 547 | 1112 |

## Method and limitations

- Synthetic queries are built from hadith-api texts only (HadeethEnc's terms forbid
  modifying its texts), with seeded noise: truncation, dropped and swapped words, letter
  confusions and removed diacritics. "reworded" here means surface noise, not a real
  paraphrase; real paraphrases need the hand-labelled set (planned).
- "translated" queries are published translations from the corpus, so their exact text
  is indexed; this measures matching of forwarded translations, not machine-translated
  or paraphrased ones.
- Gold labels are compared at cluster level (identical normalized matn). FOUND
  precision counts an answer as right when the gold is the best-matching wording shown
  or a near-identical wording listed with it (policy Q9); "strict" only when the
  best-matching wording itself is the gold. The "lenient" columns also accept clusters
  whose Arabic matn contains the gold matn almost word for word (trigram word
  similarity >= 0.9). The FOUND precision gate uses the Q9 value; strict is reported
  next to it and was held at >= 0.96 on dev during calibration.
- Negatives: hand-written everyday messages (not_hadith) and held-out hadiths with no
  near-duplicate in the corpus (not_in_corpus). Leave-gold-out negatives (positive
  queries searched without their source, for sources with no near-duplicate) are used
  in calibration (dev) and reported separately for test; they are not in the tables.
- Not yet covered: misattributed and variant forwards, real forwards (OCR has its own
  report).
- Every report, including those of earlier decision rules, is kept in `eval/reports/`;
  the history and the reasons for each change are in `eval/reports/README.md`.
