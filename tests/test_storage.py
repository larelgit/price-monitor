"""CSV storage round-tripping, last-price lookup, and drop-detection logic."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from price_monitor.monitor import PriceChange
from price_monitor.storage import (
    CSV_FIELDS,
    PriceHistoryStore,
    PriceRecord,
    utc_now_iso,
)


def make_record(name: str, price: str, url: str = "https://x/p") -> PriceRecord:
    return PriceRecord(
        timestamp=utc_now_iso(),
        product_name=name,
        site="books_toscrape",
        url=url,
        price=Decimal(price),
        currency="GBP",
    )


class TestPriceHistoryStore:
    def test_append_writes_header_and_row(self, tmp_path: Path) -> None:
        store = PriceHistoryStore(tmp_path / "history.csv")
        store.append(make_record("Book A", "10.00"))

        lines = (tmp_path / "history.csv").read_text(encoding="utf-8").splitlines()
        assert lines[0] == ",".join(CSV_FIELDS)
        assert "Book A" in lines[1]

    def test_round_trip_preserves_decimal(self, tmp_path: Path) -> None:
        store = PriceHistoryStore(tmp_path / "history.csv")
        store.append(make_record("Book A", "51.77"))
        store.append(make_record("Book A", "0.99"))

        records = store.all_records()
        assert [r.price for r in records] == [Decimal("51.77"), Decimal("0.99")]
        assert all(isinstance(r.price, Decimal) for r in records)

    def test_all_records_empty_when_file_missing(self, tmp_path: Path) -> None:
        store = PriceHistoryStore(tmp_path / "nope.csv")
        assert store.all_records() == []

    def test_last_price_returns_most_recent(self, tmp_path: Path) -> None:
        store = PriceHistoryStore(tmp_path / "history.csv")
        store.append(make_record("Book A", "10.00"))
        store.append(make_record("Book A", "9.00"))
        store.append(make_record("Book B", "5.00"))

        assert store.last_price("Book A").price == Decimal("9.00")
        assert store.last_price("Book B").price == Decimal("5.00")

    def test_last_price_none_for_unseen_product(self, tmp_path: Path) -> None:
        store = PriceHistoryStore(tmp_path / "history.csv")
        store.append(make_record("Book A", "10.00"))
        assert store.last_price("Brand New Book") is None

    def test_last_price_respects_url_filter(self, tmp_path: Path) -> None:
        store = PriceHistoryStore(tmp_path / "history.csv")
        store.append(make_record("Book A", "10.00", url="https://x/old"))
        # Same name, different URL -> treated as a fresh history.
        assert store.last_price("Book A", url="https://x/new") is None
        assert store.last_price("Book A", url="https://x/old").price == Decimal("10.00")


def change(new: str, old: str | None, target: str | None = None) -> PriceChange:
    return PriceChange(
        product_name="Book",
        url="https://x/p",
        currency="GBP",
        new_price=Decimal(new),
        old_price=Decimal(old) if old is not None else None,
        target_price=Decimal(target) if target is not None else None,
    )


class TestDropDetection:
    def test_strict_drop_is_an_alert(self) -> None:
        c = change(new="9.00", old="10.00")
        assert c.is_drop and c.is_alert
        assert c.pct_drop == Decimal("10")

    def test_equal_price_is_not_a_drop(self) -> None:
        c = change(new="10.00", old="10.00")
        assert not c.is_drop and not c.is_alert

    def test_price_increase_is_not_a_drop(self) -> None:
        c = change(new="11.00", old="10.00")
        assert not c.is_drop and not c.is_alert

    def test_first_sighting_is_not_a_drop(self) -> None:
        c = change(new="10.00", old=None)
        assert not c.is_drop
        assert c.pct_drop is None
        assert not c.is_alert

    def test_target_hit_alerts_even_without_drop(self) -> None:
        # First sighting (no old price) but at/below target -> alert.
        c = change(new="40.00", old=None, target="45.00")
        assert c.hit_target and c.is_alert and not c.is_drop

    def test_target_not_hit(self) -> None:
        c = change(new="50.00", old="50.00", target="45.00")
        assert not c.hit_target and not c.is_alert

    @pytest.mark.parametrize(
        "new, old, expected",
        [("75.00", "100.00", "25.0"), ("50.00", "51.77", "3.4")],
    )
    def test_pct_drop_rounding(self, new: str, old: str, expected: str) -> None:
        c = change(new=new, old=old)
        assert f"{c.pct_drop:.1f}" == expected
