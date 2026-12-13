"""Telegram bot notifier (spec: alerts). The bot token is a secret: never logged or echoed."""

import httpx

from swing_edge.core.errors import DataSourceError

API = "https://api.telegram.org"
MAX_MESSAGE = 4000  # Telegram's limit is 4096 characters


class TelegramNotifier:
    """`Notifier` that posts to one chat."""

    def __init__(
        self, token: str, chat_id: str, *, transport: httpx.BaseTransport | None = None
    ) -> None:
        self._url = f"{API}/bot{token}/sendMessage"
        self._chat_id = chat_id
        self._http = httpx.Client(timeout=20.0, transport=transport)

    def send(self, text: str) -> None:
        payload = {"chat_id": self._chat_id, "text": text[:MAX_MESSAGE]}
        try:
            response = self._http.post(self._url, json=payload)
        except httpx.TransportError as exc:
            raise DataSourceError(f"telegram unreachable: {type(exc).__name__}") from exc
        if response.status_code != httpx.codes.OK:
            # The URL contains the token, so only the status is reported.
            raise DataSourceError(f"telegram returned HTTP {response.status_code}")
