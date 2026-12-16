"""Polite async HTTP fetching for OLX search pages."""

from __future__ import annotations

import asyncio
import logging
import random
from collections.abc import Sequence
from decimal import Decimal
from urllib.parse import urlencode

import httpx

log = logging.getLogger(__name__)

BASE_URL = "https://www.olx.pl/oferty/"

# A small set of current desktop browser User-Agents. Rotating them keeps
# request headers from looking frozen between checks. It is not a way around
# rate limits: requests stay sequential and spaced by the delay below.
DEFAULT_USER_AGENTS = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64; rv:133.0) Gecko/20100101 Firefox/133.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_5) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Safari/605.1.15",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36 Edg/130.0.0.0",
)


class FetchError(RuntimeError):
    """Raised when an OLX search page cannot be retrieved."""


def build_search_url(query: str, max_price: Decimal | None = None) -> str:
    params: dict[str, str] = {"q": query}
    if max_price is not None:
        amount = int(max_price) if max_price == max_price.to_integral_value() else f"{max_price:f}"
        params["search[filter_float_price:to]"] = str(amount)
    return f"{BASE_URL}?{urlencode(params)}"


class OlxFetcher:
    """Fetches pages one at a time, with a random pause between requests."""

    def __init__(
        self,
        *,
        min_delay_seconds: float = 4.0,
        max_delay_seconds: float = 9.0,
        timeout_seconds: float = 20.0,
        user_agents: Sequence[str] = DEFAULT_USER_AGENTS,
        client: httpx.AsyncClient | None = None,
        rng: random.Random | None = None,
    ) -> None:
        self._min_delay = min_delay_seconds
        self._max_delay = max_delay_seconds
        self._timeout = timeout_seconds
        agents = tuple(ua.strip() for ua in user_agents if ua and ua.strip())
        self._user_agents = agents or DEFAULT_USER_AGENTS
        self._client = client
        self._owns_client = client is None
        self._rng = rng or random.Random()
        self._last_finished: float | None = None

    async def __aenter__(self) -> "OlxFetcher":
        if self._client is None:
            self._client = httpx.AsyncClient(
                timeout=httpx.Timeout(self._timeout),
                follow_redirects=True,
                headers={
                    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                    "Accept-Language": "pl-PL,pl;q=0.9,en;q=0.6",
                },
            )
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        if self._owns_client and self._client is not None:
            await self._client.aclose()
            self._client = None

    async def _polite_wait(self) -> None:
        if self._last_finished is None:
            return
        delay = self._rng.uniform(self._min_delay, self._max_delay)
        elapsed = asyncio.get_running_loop().time() - self._last_finished
        if elapsed < delay:
            await asyncio.sleep(delay - elapsed)

    async def fetch(self, url: str) -> str:
        if self._client is None:
            raise RuntimeError("OlxFetcher must be used as an async context manager")

        await self._polite_wait()
        headers = {
            "User-Agent": self._rng.choice(self._user_agents),
            "Referer": "https://www.olx.pl/",
        }
        try:
            response = await self._client.get(url, headers=headers)
        except httpx.HTTPError as exc:
            raise FetchError(f"request failed: {exc.__class__.__name__}") from exc
        finally:
            self._last_finished = asyncio.get_running_loop().time()

        if response.status_code == 429:
            retry_after = response.headers.get("Retry-After")
            suffix = f" (Retry-After: {retry_after})" if retry_after else ""
            raise FetchError(f"HTTP 429, OLX is rate limiting us{suffix}")
        if response.status_code >= 400:
            raise FetchError(f"HTTP {response.status_code} for {url}")
        return response.text
