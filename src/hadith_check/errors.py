"""Errors shared by the API, the worker and the bot (no heavy imports)."""

from __future__ import annotations

__all__ = ["CheckTimeoutError", "ImageRejectedError"]


class ImageRejectedError(ValueError):
    """An image was refused; ``code`` is one of too_large, unsupported, unreadable."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class CheckTimeoutError(TimeoutError):
    """A check (text or image) did not finish in time."""
