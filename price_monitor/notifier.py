"""Telegram notifications via the Bot API (plain HTTP, no extra dependencies).

This module is the *transport + presentation* layer: it knows how to turn a
list of detected price changes into a nicely formatted message and POST it to
Telegram. Deciding *what* counts as a change lives in
:mod:`price_monitor.monitor`.

Secrets are read exclusively from the environment — they are never accepted as
literals in config or committed anywhere.
"""

from __future__ import annotations

import html
import logging
import os
from decimal import Decimal
from typing import TYPE_CHECKING, Sequence

import requests

if TYPE_CHECKING:  # avoid a runtime import cycle with monitor.py
    from price_monitor.monitor import PriceChange

logger = logging.getLogger(__name__)

TELEGRAM_API_TEMPLATE = "https://api.telegram.org/bot{token}/sendMessage"
DEFAULT_TIMEOUT_SECONDS = 15.0

#: Currency code -> display symbol. Falls back to the code itself.
_CURRENCY_SYMBOLS = {"GBP": "£", "USD": "$", "EUR": "€"}


def format_money(amount: Decimal, currency: str) -> str:
    """Render a money amount like ``£51.77`` or ``$69.00``."""

    symbol = _CURRENCY_SYMBOLS.get(currency, "")
    rendered = f"{symbol}{amount:.2f}"
    return rendered if symbol else f"{rendered} {currency}"


def format_alert_message(changes: "Sequence[PriceChange]") -> str:
    """Build an HTML-formatted Telegram message for one or more alerts.

    Multiple drops are batched into a single, readable message. Dynamic text
    (product names, URLs) is HTML-escaped so it is safe for ``parse_mode=HTML``.
    """

    count = len(changes)
    header = f"🔔 <b>Price drop{'s' if count != 1 else ''} detected</b> — {count} alert(s)"
    blocks: list[str] = [header]

    for change in changes:
        name = html.escape(change.product_name)
        lines = [f"📉 <b>{name}</b>"]

        if change.is_drop and change.old_price is not None:
            old = format_money(change.old_price, change.currency)
            new = format_money(change.new_price, change.currency)
            pct = change.pct_drop
            pct_text = f" (−{pct:.1f}%)" if pct is not None else ""
            lines.append(f"{old} → <b>{new}</b>{pct_text}")
        else:
            lines.append(f"Now <b>{format_money(change.new_price, change.currency)}</b>")

        if change.hit_target and change.target_price is not None:
            lines.append(
                f"🎯 At or below target {format_money(change.target_price, change.currency)}"
            )

        lines.append(html.escape(change.url))
        blocks.append("\n".join(lines))

    return "\n\n".join(blocks)


class TelegramNotifier:
    """Sends messages to a chat through the Telegram Bot API."""

    def __init__(
        self,
        token: str,
        chat_id: str,
        *,
        session: requests.Session | None = None,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
    ) -> None:
        self.token = token
        self.chat_id = chat_id
        self.session = session or requests.Session()
        self.timeout = timeout

    @classmethod
    def from_env(cls, **kwargs: object) -> "TelegramNotifier | None":
        """Build a notifier from ``TELEGRAM_BOT_TOKEN`` / ``TELEGRAM_CHAT_ID``.

        Returns ``None`` (with a clear warning) when either variable is missing,
        so the caller can keep scraping and writing the CSV without sending.
        """

        token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
        chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
        if not token or not chat_id:
            logger.warning(
                "TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID not set — "
                "notifications disabled (scrape + CSV still run)."
            )
            return None
        return cls(token, chat_id, **kwargs)  # type: ignore[arg-type]

    def send(self, text: str, *, parse_mode: str = "HTML") -> bool:
        """Send ``text`` to the configured chat. Returns ``True`` on success.

        Network or API errors are logged and swallowed (returning ``False``) so
        a notification failure never crashes the monitoring run.
        """

        url = TELEGRAM_API_TEMPLATE.format(token=self.token)
        payload = {
            "chat_id": self.chat_id,
            "text": text,
            "parse_mode": parse_mode,
            "disable_web_page_preview": True,
        }
        try:
            response = self.session.post(url, json=payload, timeout=self.timeout)
            response.raise_for_status()
            body = response.json()
        except (requests.RequestException, ValueError) as exc:
            logger.error("Failed to send Telegram message: %s", exc)
            return False

        if not body.get("ok", False):
            logger.error("Telegram API rejected message: %s", body)
            return False

        logger.info("Telegram notification sent to chat %s", self.chat_id)
        return True
