# Changelog

All notable changes to this project. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.1.0] - unreleased (release candidate)

First version: a Telegram bot that checks forwarded hadiths in Arabic, Turkish and
English against trusted collections. Retrieval only: no language model writes any part
of an answer.

### Data
- fawazahmed0/hadith-api (Unlicense) pinned to commit `df57907`: ten collections, Arabic
  with and without diacritics, Turkish and English editions, per-hadith gradings with
  grader names (41 files, SHA-256 verified).
- HadeethEnc.com (Arabic v1.8.0, Turkish v1.71.0, English v1.25.0), unmodified, credited
  with its version; weekly check for newer versions.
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
