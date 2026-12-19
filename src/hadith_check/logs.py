"""Structured JSON logs that never contain message content.

Only event names, timings, salted hashes of user ids and match statuses are logged.
``ALLOWED_FIELDS`` is enforced: any other ``extra`` field is dropped, so message text
cannot reach the logs by accident.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import sys
from datetime import UTC, datetime

__all__ = ["ALLOWED_FIELDS", "JsonFormatter", "hash_user", "setup_logging"]

ALLOWED_FIELDS = frozenset(
    {"ms", "user", "statuses", "lang", "kind", "segments", "error", "chat_type", "status"}
)


def hash_user(user_id: int, salt: str) -> str:
    """Salted, keyed hash of a Telegram user id (not reversible without the salt)."""
    return hmac.new(salt.encode(), str(user_id).encode(), hashlib.sha256).hexdigest()[:16]


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        data: dict[str, object] = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname.lower(),
            "logger": record.name,
            "event": record.getMessage(),
        }
        for k in ALLOWED_FIELDS:
            if k in record.__dict__:
                data[k] = record.__dict__[k]
        if record.exc_info and record.exc_info[0] is not None:
            data["error"] = record.exc_info[0].__name__  # type only, never the message
        return json.dumps(data, ensure_ascii=False)


def setup_logging(level: int = logging.INFO) -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level)
    # Third-party loggers can include request bodies or URLs with tokens: keep them quiet.
    for name in ("aiogram.event", "httpx", "httpcore", "uvicorn.access"):
        logging.getLogger(name).setLevel(logging.WARNING)
