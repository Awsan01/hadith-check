import json
import logging

from hadith_check.logs import JsonFormatter, hash_user


def _record(**extra: object) -> logging.LogRecord:
    rec = logging.LogRecord("t", logging.INFO, __file__, 1, "check", None, None)
    rec.__dict__.update(extra)
    return rec


def test_only_allowed_fields_are_logged() -> None:
    out = json.loads(
        JsonFormatter().format(
            _record(user="abc", ms=12, statuses=["FOUND"], text="SECRET", chat_id=99)
        )
    )
    assert out["event"] == "check"
    assert out["user"] == "abc"
    assert out["ms"] == 12
    assert out["statuses"] == ["FOUND"]
    assert "text" not in out
    assert "chat_id" not in out


def test_exception_logs_type_only() -> None:
    try:
        raise ValueError("contains SECRET message")
    except ValueError:
        import sys

        rec = _record()
        rec.exc_info = sys.exc_info()
    out = JsonFormatter().format(rec)
    assert "ValueError" in out
    assert "SECRET" not in out


def test_hash_user_is_salted_and_stable() -> None:
    assert hash_user(1, "a") == hash_user(1, "a")
    assert hash_user(1, "a") != hash_user(1, "b")
    assert hash_user(1, "a") != "1"
    assert len(hash_user(1, "a")) == 16
