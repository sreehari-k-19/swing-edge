"""Polite HTTP client: browser user agent, rate limit, retry with backoff.

Used for public NSE archive files (no website session or cookie scraping) and, with an
auth header, for read-only Upstox GET APIs (ADR 0010).
"""

import math
import time
from collections.abc import Callable, Mapping
from types import TracebackType
from typing import Protocol, Self

import httpx

from swing_edge.core.errors import DataSourceError
from swing_edge.core.log import get_logger

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
_RETRY_STATUS = frozenset({429, 500, 502, 503, 504})

log = get_logger(__name__)


class FileFetcher(Protocol):
    def get(self, url: str) -> bytes | None:
        """File bytes, or None if the file does not exist (HTTP 404)."""
        ...


class ArchiveClient:
    """`FileFetcher` over httpx. At most one request per `min_interval_s`."""

    def __init__(
        self,
        *,
        min_interval_s: float = 1.0,
        max_retries: int = 4,
        backoff_s: float = 2.0,
        timeout_s: float = 30.0,
        transport: httpx.BaseTransport | None = None,
        headers: Mapping[str, str] | None = None,
        sleep: Callable[[float], None] = time.sleep,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self._http = httpx.Client(
            headers={"User-Agent": USER_AGENT, "Accept": "*/*", **(headers or {})},
            timeout=timeout_s,
            transport=transport,
            follow_redirects=True,
        )
        self._min_interval_s = min_interval_s
        self._max_retries = max_retries
        self._backoff_s = backoff_s
        self._sleep = sleep
        self._monotonic = monotonic
        self._last_request = -math.inf

    def get(self, url: str) -> bytes | None:
        error = "no attempt made"
        for attempt in range(self._max_retries + 1):
            self._wait_turn()
            try:
                response = self._http.get(url)
            except httpx.TransportError as exc:
                error = f"{type(exc).__name__}: {exc}"
            else:
                if response.status_code == httpx.codes.OK:
                    return response.content
                if response.status_code == httpx.codes.NOT_FOUND:
                    return None
                if response.status_code not in _RETRY_STATUS:
                    raise DataSourceError(f"HTTP {response.status_code} for {url}")
                error = f"HTTP {response.status_code}"
            if attempt < self._max_retries:
                delay = self._backoff_s * 2**attempt
                log.warning("http_retry", url=url, error=error, attempt=attempt + 1, delay_s=delay)
                self._sleep(delay)
        raise DataSourceError(f"gave up on {url}: {error}")

    def _wait_turn(self) -> None:
        wait = self._last_request + self._min_interval_s - self._monotonic()
        if wait > 0:
            self._sleep(wait)
        self._last_request = self._monotonic()

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()
