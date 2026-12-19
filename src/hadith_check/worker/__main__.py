"""Run the worker: ``python -m hadith_check.worker``."""

from arq import run_worker

from hadith_check.logs import setup_logging
from hadith_check.worker.tasks import WorkerSettings


def main() -> None:
    setup_logging()
    run_worker(WorkerSettings)  # type: ignore[arg-type]


if __name__ == "__main__":
    main()
