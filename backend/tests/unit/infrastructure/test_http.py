import httpx
import pytest

from swing_edge.core.errors import DataSourceError
from swing_edge.infrastructure.market_data.http import USER_AGENT, ArchiveClient


class FakeTime:
    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


def client(statuses: list[int | Exception], t: FakeTime) -> tuple[ArchiveClient, list[str]]:
    seen: list[str] = []
    queue = list(statuses)

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers["User-Agent"])
        item = queue.pop(0)
        if isinstance(item, Exception):
            raise item
        return httpx.Response(item, content=b"data")

    c = ArchiveClient(
        min_interval_s=1.0,
        max_retries=2,
        backoff_s=2.0,
        transport=httpx.MockTransport(handler),
        sleep=t.sleep,
        monotonic=t.monotonic,
    )
    return c, seen


def test_ok_returns_bytes_with_browser_agent() -> None:
    c, seen = client([200], FakeTime())
    with c:
        assert c.get("https://x/f.zip") == b"data"
    assert seen == [USER_AGENT]


def test_404_returns_none() -> None:
    c, _ = client([404], FakeTime())
    assert c.get("https://x/f.zip") is None


def test_retries_then_succeeds_with_backoff() -> None:
    t = FakeTime()
    c, _ = client([503, httpx.ConnectError("boom"), 200], t)
    assert c.get("https://x/f.zip") == b"data"
    assert t.sleeps == [2.0, 4.0]  # backoff waits already exceed the 1 s rate limit


def test_gives_up_after_max_retries() -> None:
    c, _ = client([500, 500, 500], FakeTime())
    with pytest.raises(DataSourceError, match="gave up"):
        c.get("https://x/f.zip")


def test_forbidden_is_not_retried() -> None:
    c, _ = client([403], FakeTime())
    with pytest.raises(DataSourceError, match="HTTP 403"):
        c.get("https://x/f.zip")


def test_rate_limit_spaces_requests() -> None:
    t = FakeTime()
    c, _ = client([200, 200], t)
    c.get("https://x/a.zip")
    t.now += 0.25
    c.get("https://x/b.zip")
    assert t.sleeps == [pytest.approx(0.75)]
