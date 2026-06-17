"""Telegram notifier tests — HTTP is mocked, nothing hits the network."""

from __future__ import annotations

from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from price_monitor.monitor import PriceChange
from price_monitor.notifier import (
    TelegramNotifier,
    format_alert_message,
    format_money,
)


def drop(name: str, new: str, old: str, currency: str = "GBP", target: str | None = None) -> PriceChange:
    return PriceChange(
        product_name=name,
        url=f"https://shop/{name}",
        currency=currency,
        new_price=Decimal(new),
        old_price=Decimal(old),
        target_price=Decimal(target) if target else None,
    )


class TestFormatting:
    def test_format_money_symbols(self) -> None:
        assert format_money(Decimal("51.77"), "GBP") == "£51.77"
        assert format_money(Decimal("69"), "USD") == "$69.00"
        assert format_money(Decimal("5"), "JPY") == "5.00 JPY"  # unknown -> code

    def test_single_drop_message(self) -> None:
        msg = format_alert_message([drop("Sharp Objects", "40.00", "47.82")])
        assert "1 alert(s)" in msg
        assert "Sharp Objects" in msg
        assert "£47.82" in msg and "£40.00" in msg
        assert "−16.4%" in msg  # (47.82-40)/47.82 = 16.35% -> 16.4%

    def test_batches_multiple_drops(self) -> None:
        msg = format_alert_message(
            [drop("Book A", "9.00", "10.00"), drop("Hoodie", "60.00", "69.00", "USD")]
        )
        assert "2 alert(s)" in msg
        assert "Book A" in msg and "Hoodie" in msg
        assert "$69.00" in msg

    def test_target_line_included(self) -> None:
        msg = format_alert_message([drop("Sharp Objects", "40.00", "47.82", target="45.00")])
        assert "🎯" in msg and "£45.00" in msg

    def test_html_is_escaped(self) -> None:
        c = PriceChange(
            product_name="Tea & <Crumpets>",
            url="https://x/a?b=1&c=2",
            currency="GBP",
            new_price=Decimal("1.00"),
            old_price=Decimal("2.00"),
            target_price=None,
        )
        msg = format_alert_message([c])
        assert "Tea &amp; &lt;Crumpets&gt;" in msg
        assert "&amp;c=2" in msg


class TestTelegramNotifier:
    def _ok_session(self) -> MagicMock:
        session = MagicMock()
        response = MagicMock()
        response.json.return_value = {"ok": True, "result": {"message_id": 1}}
        response.raise_for_status.return_value = None
        session.post.return_value = response
        return session

    def test_send_posts_expected_payload(self) -> None:
        session = self._ok_session()
        notifier = TelegramNotifier("TOKEN", "12345", session=session)

        assert notifier.send("hello world") is True

        session.post.assert_called_once()
        args, kwargs = session.post.call_args
        assert args[0] == "https://api.telegram.org/botTOKEN/sendMessage"
        assert kwargs["json"]["chat_id"] == "12345"
        assert kwargs["json"]["text"] == "hello world"
        assert kwargs["json"]["parse_mode"] == "HTML"
        assert kwargs["timeout"] == notifier.timeout

    def test_send_returns_false_when_api_not_ok(self) -> None:
        session = self._ok_session()
        session.post.return_value.json.return_value = {"ok": False, "description": "bad"}
        notifier = TelegramNotifier("T", "C", session=session)
        assert notifier.send("x") is False

    def test_send_swallows_network_errors(self) -> None:
        import requests

        session = MagicMock()
        session.post.side_effect = requests.ConnectionError("boom")
        notifier = TelegramNotifier("T", "C", session=session)
        # Must not raise — a notification failure can't crash a run.
        assert notifier.send("x") is False

    def test_from_env_returns_none_without_secrets(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
        monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)
        assert TelegramNotifier.from_env() is None

    def test_from_env_builds_notifier(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "abc")
        monkeypatch.setenv("TELEGRAM_CHAT_ID", "42")
        notifier = TelegramNotifier.from_env()
        assert notifier is not None
        assert notifier.token == "abc" and notifier.chat_id == "42"
