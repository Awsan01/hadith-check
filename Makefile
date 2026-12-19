.PHONY: install lint format typecheck test test-db coverage-core check precommit \
        migrate download ingest check-updates

install:
	uv sync

lint:
	uv run ruff check .
	uv run ruff format --check .

format:
	uv run ruff format .
	uv run ruff check --fix .

typecheck:
	uv run mypy

# Unit tests; DB tests are skipped unless DATABASE_URL is set.
test:
	uv run pytest

# Gate from the plan: at least 80% coverage on core/.
coverage-core:
	uv run coverage report --include='src/hadith_check/core/*' --fail-under=80

check: lint typecheck test coverage-core

precommit:
	uv run pre-commit run --all-files

# --- Data (needs DATABASE_URL or POSTGRES_* in the environment / .env) ---
migrate:
	uv run alembic upgrade head

# Download pinned sources into data/raw/ (resumable, SHA-256 verified).
download:
	uv run python -m hadith_check.ingest.cli download

# Download, migrate, then load and link everything (idempotent; re-run to resume).
ingest: download migrate
	uv run python -m hadith_check.ingest.cli load

# HadeethEnc's terms require using its latest version; exit 1 means "update available".
check-updates:
	uv run python scripts/check_hadeethenc_updates.py
