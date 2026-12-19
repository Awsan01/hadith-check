"""HTTP client for the internal API."""

from __future__ import annotations

import httpx

from hadith_check.schemas import CheckResponse, HadithOut

__all__ = ["ApiClient", "ApiTimeoutError", "ApiUnavailableError", "ImageRejectedError"]


class ApiUnavailableError(RuntimeError):
    pass


class ApiTimeoutError(ApiUnavailableError):
    pass


class ImageRejectedError(ValueError):
    """The API refused the image (format, size or unreadable)."""


class ApiClient:
    def __init__(
        self,
        base_url: str,
        token: str | None = None,
        timeout: float = 5.0,
        image_timeout: float = 15.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        self.image_timeout = image_timeout
        # Allow a little more than the API's own timeout so it can answer 504 first.
        self._http = httpx.AsyncClient(
            base_url=base_url, headers=headers, timeout=timeout + 1.0, transport=transport
        )

    async def close(self) -> None:
        await self._http.aclose()

    async def check(self, text: str, lang: str) -> CheckResponse:
        try:
            r = await self._http.post("/v1/check", json={"text": text, "lang": lang})
        except httpx.TimeoutException as exc:
            raise ApiTimeoutError from exc
        except httpx.HTTPError as exc:
            raise ApiUnavailableError from exc
        if r.status_code == 504:
            raise ApiTimeoutError
        if r.status_code != 200:
            raise ApiUnavailableError(f"HTTP {r.status_code}")
        return CheckResponse.model_validate(r.json())

    async def check_image(self, data: bytes, lang: str) -> CheckResponse:
        """Send image bytes (held in memory only) for OCR and checking."""
        try:
            r = await self._http.post(
                "/v1/check-image",
                files={"image": ("image", data, "application/octet-stream")},
                data={"lang": lang},
                timeout=self.image_timeout + 1.0,
            )
        except httpx.TimeoutException as exc:
            raise ApiTimeoutError from exc
        except httpx.HTTPError as exc:
            raise ApiUnavailableError from exc
        if r.status_code == 504:
            raise ApiTimeoutError
        if r.status_code in (413, 415, 422):
            raise ImageRejectedError(str(r.status_code))
        if r.status_code != 200:
            raise ApiUnavailableError(f"HTTP {r.status_code}")
        return CheckResponse.model_validate(r.json())

    async def hadith(self, key: str, lang: str) -> HadithOut | None:
        try:
            r = await self._http.get(f"/v1/hadith/{key}", params={"lang": lang})
        except httpx.HTTPError as exc:
            raise ApiUnavailableError from exc
        if r.status_code == 404:
            return None
        if r.status_code != 200:
            raise ApiUnavailableError(f"HTTP {r.status_code}")
        return HadithOut.model_validate(r.json())
