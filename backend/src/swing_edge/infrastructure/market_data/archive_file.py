"""One NSE archive file per trading day: fetch once, cache forever, remember holidays."""

from collections.abc import Callable
from datetime import date

from swing_edge.core.clock import Clock, market_date
from swing_edge.infrastructure.market_data.http import FileFetcher
from swing_edge.infrastructure.market_data.raw_cache import RawCache

# A 404 for a very recent day may just mean "not published yet"; don't mark it missing.
PUBLISH_GRACE_DAYS = 2


class DailyArchiveFile:
    """Raw bytes of one dataset's daily file, e.g. bhavcopy, MTO or index close."""

    def __init__(
        self,
        fetcher: FileFetcher,
        cache: RawCache,
        clock: Clock,
        *,
        kind: str,
        suffix: str,
        url_for: Callable[[date], str],
    ) -> None:
        self._fetcher = fetcher
        self._cache = cache
        self._clock = clock
        self._kind = kind
        self._suffix = suffix
        self._url_for = url_for

    def raw(self, day: date) -> bytes | None:
        """File bytes, or None if NSE has no file for that day."""
        if (cached := self._cache.read(self._kind, day, self._suffix)) is not None:
            return cached
        if self._cache.is_marked_missing(self._kind, day):
            return None
        data = self._fetcher.get(self._url_for(day))
        if data is None:
            if (market_date(self._clock.now()) - day).days >= PUBLISH_GRACE_DAYS:
                self._cache.mark_missing(self._kind, day)
            return None
        self._cache.write(self._kind, day, self._suffix, data)
        return data
