import json

import httpx
import pytest

from swing_edge.core.errors import DataSourceError
from swing_edge.infrastructure.notifications.telegram import MAX_MESSAGE, TelegramNotifier


def notifier(status: int | Exception, seen: list[httpx.Request]) -> TelegramNotifier:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if isinstance(status, Exception):
            raise status
        return httpx.Response(status, json={"ok": status == 200})

    return TelegramNotifier("SECRET-TOKEN", "12345", transport=httpx.MockTransport(handler))


def test_send_posts_to_chat_and_truncates() -> None:
    seen: list[httpx.Request] = []
    notifier(200, seen).send("x" * 5000)
    body = json.loads(seen[0].content)
    assert body["chat_id"] == "12345" and len(body["text"]) == MAX_MESSAGE
    assert seen[0].url.path == "/botSECRET-TOKEN/sendMessage"


def test_errors_never_leak_the_token() -> None:
    with pytest.raises(DataSourceError) as bad:
        notifier(401, []).send("hi")
    assert "SECRET-TOKEN" not in str(bad.value) and "401" in str(bad.value)
    with pytest.raises(DataSourceError) as down:
        notifier(httpx.ConnectError("boom"), []).send("hi")
    assert "SECRET-TOKEN" not in str(down.value)
