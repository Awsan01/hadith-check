"""HTTP client for the internal API."""

from __future__ import annotations

import httpx

from hadith_check.schemas import CheckResponse, HadithOut

__all__ = ["ApiClient", "ApiTimeoutError", "ApiUnavailableError"]


class ApiUnavailableError(RuntimeError):
    pass


class ApiTimeoutError(ApiUnavailableError):
    pass


class ApiClient:
    def __init__(
        self,
        base_url: str,
        token: str | None = None,
        timeout: float = 5.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        headers = {"Authorization": f"Bearer {token}"} if token else {}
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
