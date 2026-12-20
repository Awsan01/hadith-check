# Contributing

Thank you for helping. Hadith Check deals with religious texts, so a few rules come
before everything else. They are the same rules the maintainers follow, from
[`CLAUDE.md`](CLAUDE.md).

## Ground rules

- **Retrieve, never generate.** No language model in the answer path: no generated,
  paraphrased, summarized, completed or "corrected" hadith text, grading or ruling.
- **Verbatim sources.** Texts and gradings are shown exactly as the source records them,
  with the grader's name and the source. Gradings are never merged or inferred.
- **No machine translation of hadith text.** Only published translations from the data,
  credited.
- **New data sources** need a license review in `docs/DATA_SOURCES.md` and the
  maintainer's approval before any code is written.
- **Privacy.** No feature may store message text, images or user IDs without an explicit
  opt-in and an updated `PRIVACY.md`.
- Questions that need a scholar go to `docs/RELIGIOUS_REVIEW.md`, not into code.

## Ways to help

- **Translations of the interface.** Native Turkish and Arabic speakers can review
  `docs/I18N_REVIEW.md` and send corrections to `src/hadith_check/bot/locales/*.json`
  (then run `uv run python scripts/i18n_review.py`).
- **Scholarly review.** Comment on the open questions in `docs/RELIGIOUS_REVIEW.md`.
- **Wrong or missing results.** Open an issue with the text you checked and what you
  expected. Do not include personal data.
- **Translation errors in HadeethEnc texts** are reported upstream to HadeethEnc
  (https://hadeethenc.com), as its terms ask; we never edit its texts.

## Development

```bash
uv sync --all-extras
uv run pre-commit install
make check            # ruff, mypy (strict on core/), pytest with coverage
```

Database tests need PostgreSQL with pgvector and pg_trgm (`DATABASE_URL`), and queue
tests need Redis (`REDIS_URL`). They are skipped otherwise. CI runs everything.

- Conventional Commits (`feat:`, `fix:`, `docs:`, `test:`, `ci:`, `chore:`,
  `refactor:`, `perf:`), one logical change per commit, a body that explains why.
- Every change needs tests. `core/` keeps at least 80% coverage (currently 100%).
- Retrieval or decision changes need a new evaluation report (`make eval`) and must not
  break the release gates in `docs/PLAN.md` without a written reason in the report.

## License

By contributing you agree that your contribution is licensed under Apache-2.0.
