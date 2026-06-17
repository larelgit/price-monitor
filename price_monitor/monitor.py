"""Orchestration: load config → scrape → compare → store → notify.

This module owns the domain logic of *what counts as an alert* (a strict price
drop versus the last recorded price, or a price at/below the configured target)
and drives a full monitoring run. It is deliberately thin: each step delegates
to a focused module so the flow reads top-to-bottom.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from decimal import Decimal

import requests

from price_monitor.config import Config, load_config
from price_monitor.notifier import TelegramNotifier, format_alert_message
from price_monitor.scraper import ScraperError, get_adapter
from price_monitor.storage import PriceHistoryStore, PriceRecord, utc_now_iso

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class PriceChange:
    """The comparison of a freshly scraped price against history & target."""

    product_name: str
    url: str
    currency: str
    new_price: Decimal
    old_price: Decimal | None
    target_price: Decimal | None

    @property
    def is_drop(self) -> bool:
        """True when there is a previous price and the new one is strictly lower."""

        return self.old_price is not None and self.new_price < self.old_price

    @property
    def hit_target(self) -> bool:
        """True when a target is set and the new price is at or below it."""

        return self.target_price is not None and self.new_price <= self.target_price

    @property
    def is_alert(self) -> bool:
        """True when this change is worth notifying about."""

        return self.is_drop or self.hit_target

    @property
    def pct_drop(self) -> Decimal | None:
        """Percentage drop vs the previous price, or ``None`` if not a drop."""

        if self.is_drop and self.old_price and self.old_price > 0:
            return (self.old_price - self.new_price) / self.old_price * 100
        return None


def run(
    config: Config,
    *,
    notifier: TelegramNotifier | None = None,
    session: requests.Session | None = None,
    dry_run: bool = False,
) -> list[PriceChange]:
    """Execute one monitoring pass and return the list of detected alerts.

    The run is resilient: a failure scraping one product is logged and skipped
    so the remaining products (and the CSV write) still complete.
    """

    store = PriceHistoryStore(config.settings.csv_path)
    session = session or requests.Session()
    alerts: list[PriceChange] = []

    logger.info("Starting run for %d product(s)", len(config.products))

    for index, product in enumerate(config.products):
        # Polite, configurable delay *between* requests (not a scheduling wait).
        if index > 0 and config.settings.request_delay_seconds > 0:
            time.sleep(config.settings.request_delay_seconds)

        try:
            adapter = get_adapter(
                product.site,
                session=session,
                user_agent=config.settings.user_agent,
                timeout=config.settings.timeout_seconds,
            )
            result = adapter.scrape(product.url)
        except ScraperError as exc:
            logger.error("Skipping %r: %s", product.name, exc)
            continue
        except Exception as exc:  # noqa: BLE001 - last-resort guard per product
            logger.exception("Unexpected error scraping %r: %s", product.name, exc)
            continue

        previous = store.last_price(product.name, product.url)
        change = PriceChange(
            product_name=product.name,
            url=product.url,
            currency=result.currency,
            new_price=result.price,
            old_price=previous.price if previous else None,
            target_price=product.target_price,
        )

        store.append(
            PriceRecord(
                timestamp=utc_now_iso(),
                product_name=product.name,
                site=product.site,
                url=product.url,
                price=result.price,
                currency=result.currency,
            )
        )

        _log_observation(change)
        if change.is_alert:
            alerts.append(change)

    _dispatch(alerts, notifier=notifier, dry_run=dry_run)
    return alerts


def _log_observation(change: PriceChange) -> None:
    """Emit a single human-readable INFO line summarising one product."""

    if change.is_drop:
        pct = change.pct_drop
        logger.info(
            "DROP  %s: %s → %s%s",
            change.product_name,
            change.old_price,
            change.new_price,
            f" (-{pct:.1f}%)" if pct is not None else "",
        )
    elif change.hit_target:
        logger.info(
            "TARGET %s: %s at/below target %s",
            change.product_name,
            change.new_price,
            change.target_price,
        )
    elif change.old_price is None:
        logger.info("NEW   %s: first sighting at %s", change.product_name, change.new_price)
    else:
        logger.info(
            "OK    %s: %s (was %s)",
            change.product_name,
            change.new_price,
            change.old_price,
        )


def _dispatch(
    alerts: list[PriceChange],
    *,
    notifier: TelegramNotifier | None,
    dry_run: bool,
) -> None:
    """Send (or, in dry-run / no-notifier mode, just log) the alert message."""

    if not alerts:
        logger.info("No price drops detected this run.")
        return

    message = format_alert_message(alerts)
    if dry_run:
        logger.info("[dry-run] Would send %d alert(s):\n%s", len(alerts), message)
        return
    if notifier is None:
        logger.warning(
            "%d alert(s) detected but no notifier configured:\n%s", len(alerts), message
        )
        return

    notifier.send(message)


def run_from_path(
    config_path: str,
    *,
    dry_run: bool = False,
    notifier: TelegramNotifier | None = None,
) -> list[PriceChange]:
    """Convenience wrapper: load the config file then :func:`run`."""

    config = load_config(config_path)
    if notifier is None and not dry_run:
        notifier = TelegramNotifier.from_env()
    return run(config, notifier=notifier, dry_run=dry_run)
