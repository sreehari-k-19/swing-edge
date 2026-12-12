"""One NSE archive file per trading day: fetch once, cache forever, remember holidays."""

from collections.abc import Callable
from datetime import date

from swing_edge.core.clock import Clock, market_date
from swing_edge.core.errors import DataSourceError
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

    def parsed[T](self, day: date, parse: Callable[[bytes, date], T]) -> T | None:
        """Parsed file for `day`, or None if there is no file.

        Any parse failure becomes `DataSourceError`, so one bad file fails only its own day.
        """
        raw = self.raw(day)
        if raw is None:
            return None
        try:
            return parse(raw, day)
        except (ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
            raise DataSourceError(f"{self._kind} {day}: cannot parse file: {exc}") from exc


class YearlyJson:
    """One NSE JSON response per calendar year.

    Past years are cached forever; the current year is cached per day, so it is
    fetched at most once a day.
    """

    def __init__(
        self,
        fetcher: FileFetcher,
        cache: RawCache,
        clock: Clock,
        *,
        kind: str,
        url_for: Callable[[int], str],
    ) -> None:
        self._fetcher = fetcher
        self._cache = cache
        self._clock = clock
        self._kind = kind
        self._url_for = url_for

    def raw(self, year: int) -> bytes:
        today = market_date(self._clock.now())
        suffix = ".json" if year < today.year else f".asof{today:%Y%m%d}.json"
        key = date(year, 1, 1)
        if (cached := self._cache.read(self._kind, key, suffix)) is not None:
            return cached
        data = self._fetcher.get(self._url_for(year))
        if data is None:
            raise DataSourceError(f"{self._kind} for {year}: not found")
        self._cache.write(self._kind, key, suffix, data)
        return data
