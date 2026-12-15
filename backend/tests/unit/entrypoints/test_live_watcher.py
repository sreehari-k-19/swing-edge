from collections.abc import Sequence
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from swing_edge.core.config import Settings
from swing_edge.core.errors import DataSourceError
from swing_edge.entrypoints.live_watcher import LiveWatcher
from swing_edge.infrastructure.persistence.db import make_engine, make_session_factory
from swing_edge.infrastructure.persistence.migrations import upgrade


class Clock:
    def now(self) -> datetime:
        return datetime(2026, 12, 14, 5, 0, tzinfo=UTC)  # Monday 10:30 IST


class Down:
    def last_prices(self, symbols: Sequence[str]) -> dict[str, Decimal]:
        raise DataSourceError("upstox down")


def watcher(tmp_path: Path, **env: object) -> LiveWatcher:
    url = f"sqlite:///{tmp_path / 'w.db'}"
    upgrade(url)
    settings = Settings(database_url=url, data_dir=tmp_path, **env)  # type: ignore[arg-type]
    return LiveWatcher(settings, make_session_factory(make_engine(url)), Clock())


def test_off_without_a_token_and_when_switched_off(tmp_path: Path) -> None:
    w = watcher(tmp_path)
    w.start()
    assert not w.status().running and "no Upstox token" in w.status().reason
    w2 = watcher(tmp_path, live_watch=False)
    w2.start()
    assert "SWING_LIVE_WATCH=false" in w2.status().reason


def test_nothing_to_watch_is_reported_even_when_the_source_is_down(tmp_path: Path) -> None:
    w = watcher(tmp_path)
    w._one(Down())  # one poll, no thread
    assert w.status().running and w.status().reason.startswith("nothing to watch")
    assert w.status().last_error is None
