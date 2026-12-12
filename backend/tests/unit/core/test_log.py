import json

import pytest

from swing_edge.core.log import configure_logging, get_logger


def test_json_log_line_has_context(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging("INFO", json=True)
    get_logger("test").info("candles_loaded", symbol="ABC", rows=10)
    record = json.loads(capsys.readouterr().err.strip())
    assert record["event"] == "candles_loaded"
    assert record["symbol"] == "ABC"
    assert record["rows"] == 10
    assert record["level"] == "info"
    assert record["module"] == "test"
    assert "timestamp" in record


def test_level_filters_lower_messages(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging("WARNING", json=True)
    get_logger("test").info("hidden")
    assert capsys.readouterr().err == ""


def test_console_mode(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging("info", json=False)
    get_logger("test").warning("pretty")
    assert "pretty" in capsys.readouterr().err
