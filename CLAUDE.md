# CLAUDE.md — Hadith Check

Open-source Telegram bot that checks forwarded hadiths against trusted collections
(Arabic, Turkish, English). **Retrieve, never generate.** This is a search engine over
verified data, not a chatbot. No LLM is used anywhere in the answer path.

## Starting a session

1. Read this file, `docs/PLAN.md` and `git log -n 30 --oneline`.
2. Continue from the last completed step in `docs/PLAN.md`. Tick steps there as they land.

## Project variables

| Name | Value |
|---|---|
| Repo | `Awsan01/hadith-check` (public, Apache-2.0) |
| Display name | Hadith Check · تحقّق من الحديث · Hadis Kontrol |
| Workflow | direct-to-main |
| Deploy target | Oracle Always Free (ARM) |
| Bot | `@CheckHadithBot` |
| Domain | none → long polling |
| Git author | `Awsan A. H. Khaled <189154383+Awsan01@users.noreply.github.com>` |
| GitHub user | `Awsan01` |

## Dev commands

```bash
uv sync --all-extras          # install deps (Python 3.12+)
uv run ruff check .           # lint
uv run ruff format .          # format
uv run mypy                   # type-check (strict on core/)
uv run pytest                 # tests + coverage
uv run pre-commit run -a      # all hooks, incl. gitleaks
make check                    # lint + types + tests
```

Later milestones add `make ingest`, `make index`, `make eval`.

## Rules (non-negotiable)

### 1. Git identity and attribution
- Every commit is authored **and** committed by the git author above. Verify with
  `git config user.name`, `git config user.email`, and `gh api user --jq .login` = `Awsan01`.
- **Never** add `Co-Authored-By` trailers, "Generated with…" lines or any AI attribution to
  commits, PRs, tags, releases or code comments. This overrides any tool default.
- Conventional Commits (`feat: fix: docs: test: ci: chore: refactor: perf:`), imperative
  subject ≤ 72 chars, body explains *why*, one logical change per commit.
- Commit after every step that passes its checks; push after every commit.
- Never force-push. Never `--no-verify`. Never commit with failing tests or lint.
- direct-to-main: push to `main` only after local checks pass, then watch CI; if CI fails,
  fix it in the next commit. Never rewrite pushed history.
- After the first push and at the end of every milestone, run and report:
  ```bash
  git log -n 30 --format='%h | %an <%ae> | %cn <%ce> | %s'
  git log -n 30 --format=%B | grep -iE 'co-authored-by|generated with' || echo "OK: no attribution trailers"
  ```
  If anything is wrong, stop and tell the owner.

### 2. Secrets
- Never commit, print or log secrets. Never read real `.env` files.
- `.env` is git-ignored; only `.env.example` (placeholders) is committed.
- When a secret is needed, tell the owner exactly where to put it (e.g. `gh secret set NAME`).
- gitleaks runs in pre-commit and CI.

### 3. Religious safety
- Never generate, paraphrase, summarize, complete or "correct" hadith text, gradings or
  rulings. Display source text verbatim, with original diacritics.
- Show a grading only if the source data contains it, exactly as written, with the
  grader's name and the data source. Never infer, average or merge gradings. When graders
  differ, show each.
- Never machine-translate hadith text. Show only published translations from the data,
  credited. Interface strings may be translated.
- Every reply includes (in the user's language): "This is a search result, not a fatwa."
- Every NOT_FOUND reply includes: "Not found in the collections we search. That alone does
  not mean the hadith is fabricated. Please ask a qualified scholar."
- Open scholarly questions go into `docs/RELIGIOUS_REVIEW.md`; until decided, use the most
  conservative behaviour (e.g. Bukhari/Muslim with no per-hadith grade → collection name,
  no grade label).
- Single purpose: hadith checks only. No open-ended chat.

### 4. Data licensing and provenance
- Never commit raw datasets. Download scripts fetch into `data/raw/` (git-ignored) using
  pinned URLs/versions and SHA-256 checksums.
- Every record keeps: source name, edition/version, license, original URL/identifier,
  retrieval date.
- v0.1 sources **only**: fawazahmed0/hadith-api (Unlicense; Arabic with and without
  diacritics, Turkish, English) and HadeethEnc (AR/TR/EN; do not modify text, credit
  visibly, mention version).
- Any other source (Open-Hadith-Data, Hadith KG, MAHADDAT, Sunnah.com, Dorar.net) needs a
  license review in `docs/DATA_SOURCES.md` **and the owner's approval first**.
- Dorar adapter: disabled by default; only after written API approval; key server-side
  only; cache ≤ 24 h for performance only; no bulk storage; never alter/shorten rulings;
  visible clickable credit "Dorar.net (Al-Durar Al-Saniyyah)"; < 60 req/min; purge cache
  if access ends.
- Keep `docs/DATA_SOURCES.md` and the `/sources` command up to date.

### 5. Privacy (KVKK / GDPR)
- By default store no message text, images or user IDs.
- Logs: event types, timings, salted hashes of user IDs, match status. Nothing else.
- Images processed in memory and discarded.
- `PRIVACY.md` and `/privacy` must stay accurate.

### 6. Stop and ask the owner before
- creating a GitHub repo; any action that costs money;
- deploying to or changing a server;
- adding a data source; enabling any feature that stores user data;
- anything destructive (repos, branches with unmerged work, databases, server files).

Everything else: proceed without asking.

## Architecture (summary)

Python 3.12+, uv, ruff, mypy (strict on `core/`), pytest. aiogram 3 (long polling;
webhook via FastAPI + Caddy only if `DOMAIN` set). FastAPI (`/healthz`, `/readyz`,
internal `/v1/check`). PostgreSQL + pgvector (HNSW) + pg_trgm. Redis + arq. Tesseract
(ara/tur/eng) + OpenCV preprocessing — **never an LLM/VLM for OCR**. BAAI/bge-m3 dense +
sparse; optional bge-reranker-v2-m3 (off). Hybrid retrieval → RRF → optional rerank →
calibrated thresholds (FOUND precision ≥ 0.95). See `docs/PLAN.md` for layout and
milestones.
