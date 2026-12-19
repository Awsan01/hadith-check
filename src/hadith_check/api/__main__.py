"""Run the API: ``python -m hadith_check.api``."""

import uvicorn

from hadith_check.api.app import create_app
from hadith_check.config import get_settings
from hadith_check.logs import setup_logging


def main() -> None:
    setup_logging()
    s = get_settings()
    uvicorn.run(create_app(s), host=s.api_host, port=s.api_port, log_config=None, access_log=False)


if __name__ == "__main__":
    main()
