# Plan

Living checklist. Tick a step when its commit is on `main` with green CI.

## M0 — Foundation
- [x] Confirm project variables
- [ ] Repo settings: public, description, topics, secret scanning + push protection
      (must be done by the owner; the dev environment cannot change repo settings)
- [x] LICENSE (Apache-2.0), README skeleton, `.gitignore`, `.env.example`
- [x] `CLAUDE.md`, `.claude/settings.json`, `docs/PLAN.md`
- [x] Python project skeleton (uv, ruff, mypy, pytest)
- [x] pre-commit (ruff, ruff-format, whitespace fixers, gitleaks)
- [x] CI skeleton (lint, type-check, tests, gitleaks)
- [x] Attribution check

## M1 — Data ingestion
- [x] Pinned downloaders with SHA-256 checksums → `data/raw/`
- [x] hadith-api loader (ara, ara-nodiacritics, tur, eng editions)
- [x] HadeethEnc loader (AR/TR/EN); terms reviewed in `docs/DATA_SOURCES.md`
- [x] HadeethEnc version check (`make check-updates`, weekly workflow)
- [x] Provenance model on every record
- [x] Arabic normalizer (diacritics, tatweel, alef/hamza, ى/ة, digits, honorifics)
- [x] isnad/matn split (heuristic; method recorded per row)
- [x] DB schema + Alembic migrations (pgvector, pg_trgm, UTF-8 locale)
- [x] CI test: pg_trgm similarity on Arabic
- [x] Dedup and cross-source linking (exact normalized matn → `cluster_id`)
- [x] `make ingest` + tests

## M2 — Retrieval core and evaluation
- [ ] bge-m3 dense + sparse embeddings; resumable `make index`
- [ ] Kaggle notebook to build the index → Release asset
- [ ] Dense (HNSW), sparse, trigram search; RRF fusion
- [ ] Decision logic (FOUND / CLOSEST / NOT_FOUND) with calibrated thresholds
- [ ] Synthetic eval generator (truncation, typos, diacritics, merges, cross-lingual)
- [ ] Metrics (R@1/5/10, MRR, FOUND precision, coverage, NOT_FOUND acc, latency)
- [ ] `make eval` → `eval/reports/<date>.{md,json}`; first report

## M3 — Telegram bot (text)
- [x] aiogram handlers, `/start /help /sources /privacy /about /lang`, group `/check`
- [x] i18n AR/TR/EN + completeness test + `docs/I18N_REVIEW.md` (native review pending)
- [x] Reply formatter with safety lines + share button
- [x] Rate limits (in memory, per salted user hash), timeouts, error messages
- [x] `/v1/check` and `/v1/hadith/{key}` API, `/healthz`, `/readyz`
- [x] `PRIVACY.md`, JSON logs with an allow-list of fields
- [ ] Try the bot in Telegram (needs the bot token and the built index; M6)
- [ ] Webhook mode (only if `DOMAIN` is set; M5/M6)

## M4 — Images
- [ ] OCR interface; Tesseract engine; OpenCV preprocessing
- [ ] Rendered-image OCR eval set and report

## M5 — Production hardening
- [x] Multi-arch non-root image (Ubuntu 24.04, CPU torch, Tesseract); compose with
      postgres, redis, migrate, worker, api, bot, caddy (webhook), cli (tools)
- [x] arq worker queue (Redis without persistence, results deleted on read)
- [x] Health checks, `/metrics`, JSON logs, uptime heartbeat, webhook mode
- [x] Least-privilege DB roles (owner vs read-only runtime), read-only containers
- [x] CI Docker build + smoke test; release workflow (GHCR, multi-arch); CodeQL;
      Dependabot (uv, docker, compose, actions)
- [x] Load test against the full stack (`eval/reports/2026-12-20-load.md`)

## M6 — Live
- [x] `deploy/bootstrap.sh` (Docker, firewall, unattended upgrades, swap, deploy user,
      nightly backups), `deploy/backup.sh`
- [x] Deploy workflow (SSH, pinned host key, pull, restart, smoke test; off until
      `DEPLOY_ENABLED=true`), smoke test in the image, `docs/RUNBOOK.md`
- [x] Bot profile command (commands and descriptions in AR/TR/EN)
- [x] Landing page (GitHub Pages, AR RTL/TR/EN)
- [x] CITATION.cff, CONTRIBUTING, CODE_OF_CONDUCT, SECURITY, CHANGELOG
- [x] Build-index workflow (8 parallel CPU jobs; tarball + SHA256SUMS on the release)
- [x] Full stack tested locally with compose: ingest, index import, smoke test OK, load test
- [ ] Owner: push tag `v0.1.0-rc.1` (this environment cannot push tags), run *Build index*
- [ ] Owner: server, bot token, secrets, repo public + Pages + secret scanning, first deploy
- [ ] Release `v0.1.0` once the bot is live

## M7 — Next steps
- [x] Separate several hadiths pasted into one paragraph (`core/split.py`, behind
      `SPLIT_MERGED`, off: better on merged messages, worse on not-in-corpus negatives)
- [x] Optional reranker (bge-reranker-v2-m3, behind `RERANKER_ENABLED`, off: several
      seconds per query on CPU; for bigger hardware)
- [x] Variant-aware decision experiment (behind `VARIANT_AWARE`, off; policy question Q9)
- [ ] Needs the owner's approval first (rules): scholar-reviewed list of fabricated
      hadiths, `/donate` + `/forget`, Dorar adapter, WhatsApp Cloud API
- [ ] Hand-labelled set of real forwards; comparison with general AI assistants;
      bge-m3 fine-tuning (research)

## Release gates (v0.1)
- Recall@5 ≥ 0.90 on Arabic exact + partial
- FOUND precision ≥ 0.95
- p95 latency ≤ 3 s text, ≤ 8 s image, on 2 vCPU
