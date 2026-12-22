# Changelog

All notable changes to this project. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.1.0] - unreleased (release candidate)

### Changes since the first release candidate build (beta)
- Near-identical wordings (owner's decision on Q9): when other collections have a
  near-identical wording of the match, the reply is FOUND with the best-matching wording
  and lists the others as "similar wording also in", never as "the same hadith". The
  cut-off is calibrated on the dev set; different hadiths still give CLOSEST.
- Not-in-corpus safety gate: at most 1% of texts that are not in the collections may get
  FOUND. The decision is calibrated with leave-gold-out negatives (dev queries searched
  without their source) as well as the held-out hadiths. On the test set FOUND precision is
  0.995 and coverage 0.66 (0.79 before); FOUND on not-in-corpus texts fell from 10% to
  2.2%, still above the 1% gate (`eval/reports/2026-12-21.md`). Not-in-corpus negatives
  are now chosen with a two-way check (no searchable text contains or covers the source)
  and the gate counts held-out and leave-gold-out texts together: 7 of 321 (2.2%), still
  above the gate (`eval/reports/2026-12-21-two-way-negatives.md`). Calibrated against 517
  dev negatives, the decision now passes it: 1 of 321 (0.3%), FOUND precision 0.998, at
  the cost of coverage (0.57; more answers are CLOSEST) (`eval/reports/2026-12-22-explained.md`).
- Every check is answered in one Telegram message. HadeethEnc texts are shown whole or
  replaced by a link to the entry, never cut; hadith-api's Turkish and English editions
  are shown first, HadeethEnc's translation when it is the only one (credited, with its
  version and a link to the full entry).
- Screenshots: the reply shows the text that was read; when the reading is unreliable
  (a confidence cut-off per script, chosen on a new OCR dev set), the bot does not
  search and asks for the text instead. On the OCR test images it set aside 31
  of 60 bad readings and 10 of 180 good ones; image p95 2.9 s
  (`eval/reports/2026-12-21-ocr.md`).
- `eval/real/`: a labelling template and scoring for real forwarded messages; the
  messages are never committed, only aggregate results, reported separately.
- HadeethEnc version check runs daily and opens an issue when a new version appears.
- Bot username `@CheckHadithBot`; README, landing page and bot description marked beta.
- Deploy and Pages run only from `main` (deploy also from `v*` tags).

First version: a Telegram bot that checks forwarded hadiths in Arabic, Turkish and
English against trusted collections. Retrieval only: no language model writes any part
of an answer.

### Data
- fawazahmed0/hadith-api (Unlicense) pinned to commit `df57907`: ten collections, Arabic
  with and without diacritics, Turkish and English editions, per-hadith gradings with
  grader names (41 files, SHA-256 verified).
- HadeethEnc.com (Arabic v1.8.0, Turkish v1.71.0, English v1.25.0), unmodified, credited
  with its version; daily check for newer versions.
- 40,094 hadiths, 146,849 texts, 75,776 gradings; identical texts across collections are
  linked into clusters.

### Search
- Arabic, Turkish and English normalization for search (the original text is always
  what is shown); heuristic isnad/matn split.
- Hybrid retrieval: bge-m3 dense vectors (pgvector HNSW), bge-m3 sparse weights
  (sparsevec), character trigrams (pg_trgm), fused with Reciprocal Rank Fusion.
- FOUND / CLOSEST / NOT_FOUND decision: a 9-feature logistic model of "the top candidate
  is right", fitted on a dev set with out-of-fold cut-offs (no language model).
- Text evaluation (1,280 test items, `eval/reports/2026-12-20.md`): FOUND precision
  0.958, Recall@5 0.941 overall and 0.955 on Arabic exact/partial quotes, coverage 0.79,
  NOT_FOUND accuracy 0.87, p95 latency 1.3 s; all v0.1 gates pass.
- OCR for screenshots: OpenCV preprocessing and Tesseract (ara, tur, eng). No language
  or vision-language model is used for OCR.
- OCR evaluation (240 rendered images, `eval/reports/2026-12-20-ocr.md`): p95 latency
  2.8 s; Recall@5 0.92, FOUND precision 0.953.
- Load test of the full stack (`eval/reports/2026-12-20-load.md`): about 2 checks per
  second on 4 CPUs with no errors.

### Bot and service
- Telegram bot (aiogram 3): text, forwards, captions, screenshots, group `/check`,
  `/sources`, `/privacy`, `/about`, `/lang`, Share button; interface in Arabic, Turkish
  and English; safety lines on every reply; per-user rate limit.
- Internal API (FastAPI) and arq worker over Redis without persistence; health,
  readiness and Prometheus metrics; optional uptime heartbeat; optional webhook mode.
- Privacy: no message text, images or user IDs are stored; logs hold only event types,
  timings, salted user hashes and match statuses.

### Operations
- Multi-arch non-root Docker image; hardened compose stack with least-privilege database
  roles; server bootstrap, nightly backups, deploy workflow with smoke test; runbook.
- Research-grade evaluation harness with synthetic text and rendered-image test sets;
  reports in `eval/reports/`.
- Landing page in Arabic, Turkish and English.
