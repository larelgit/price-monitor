"""End-to-end orchestration tests for monitor.run() — no network, no Telegram."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from price_monitor import monitor
from price_monitor.config import Config, Product, Settings
from price_monitor.scraper import ScrapeResult, ScraperError
from price_monitor.storage import PriceHistoryStore


class FakeAdapter:
    """Returns canned prices keyed by URL, or raises to simulate a failure."""

    currency = "GBP"

    def __init__(self, prices: dict[str, Decimal | Exception]) -> None:
        self._prices = prices

    def scrape(self, url: str) -> ScrapeResult:
        value = self._prices[url]
        if isinstance(value, Exception):
            raise value
        return ScrapeResult(name=f"Product@{url}", price=value, currency=self.currency, url=url)


@pytest.fixture
def patched_adapter(monkeypatch: pytest.MonkeyPatch):
    """Patch monitor.get_adapter to hand back a FakeAdapter we control."""

    def _apply(prices: dict[str, Decimal | Exception]) -> None:
        adapter = FakeAdapter(prices)
        monkeypatch.setattr(monitor, "get_adapter", lambda *a, **k: adapter)

    return _apply


def make_config(tmp_path: Path, products: list[Product]) -> Config:
    settings = Settings(csv_path=str(tmp_path / "history.csv"), request_delay_seconds=0)
    return Config(settings=settings, products=tuple(products))


def test_first_run_records_prices_without_alerts(tmp_path: Path, patched_adapter) -> None:
    patched_adapter({"u1": Decimal("10.00")})
    config = make_config(tmp_path, [Product("A", "books_toscrape", "u1")])
    notifier = MagicMock()

    alerts = monitor.run(config, notifier=notifier)

    assert alerts == []
    notifier.send.assert_not_called()
    assert PriceHistoryStore(config.settings.csv_path).last_price("A").price == Decimal("10.00")


def test_second_run_detects_drop_and_notifies(tmp_path: Path, patched_adapter) -> None:
    product = Product("A", "books_toscrape", "u1")

    patched_adapter({"u1": Decimal("10.00")})
    monitor.run(make_config(tmp_path, [product]))  # seed history at 10.00

    patched_adapter({"u1": Decimal("8.50")})  # price drops
    notifier = MagicMock()
    alerts = monitor.run(make_config(tmp_path, [product]), notifier=notifier)

    assert len(alerts) == 1 and alerts[0].is_drop
    notifier.send.assert_called_once()
    assert "A" in notifier.send.call_args.args[0]


def test_one_failing_product_does_not_abort_run(tmp_path: Path, patched_adapter) -> None:
    patched_adapter({"good": Decimal("5.00"), "bad": ScraperError("boom")})
    config = make_config(
        tmp_path,
        [
            Product("Bad", "books_toscrape", "bad"),
            Product("Good", "books_toscrape", "good"),
        ],
    )

    alerts = monitor.run(config, notifier=MagicMock())

    assert alerts == []
    store = PriceHistoryStore(config.settings.csv_path)
    assert store.last_price("Good").price == Decimal("5.00")  # still recorded
    assert store.last_price("Bad") is None  # failed scrape wrote nothing


def test_dry_run_never_sends(tmp_path: Path, patched_adapter) -> None:
    product = Product("A", "books_toscrape", "u1")
    patched_adapter({"u1": Decimal("10.00")})
    monitor.run(make_config(tmp_path, [product]))

    patched_adapter({"u1": Decimal("7.00")})
    notifier = MagicMock()
    alerts = monitor.run(make_config(tmp_path, [product]), notifier=notifier, dry_run=True)

    assert len(alerts) == 1
    notifier.send.assert_not_called()
