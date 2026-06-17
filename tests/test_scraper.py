"""Adapter parsing tests — fully offline against saved HTML fixtures."""

from __future__ import annotations

from decimal import Decimal

import pytest

from price_monitor.scraper import (
    ADAPTERS,
    BooksToScrapeAdapter,
    ScraperError,
    ScrapingCourseAdapter,
    get_adapter,
    parse_price,
)
from tests.conftest import load_fixture


class TestParsePrice:
    @pytest.mark.parametrize(
        "raw, expected",
        [
            ("£51.77", Decimal("51.77")),
            ("$69.00", Decimal("69.00")),
            ("  £1,299.00  ", Decimal("1299.00")),
            ("USD 42", Decimal("42")),
            ("£0.99", Decimal("0.99")),
        ],
    )
    def test_extracts_decimal(self, raw: str, expected: Decimal) -> None:
        assert parse_price(raw) == expected

    @pytest.mark.parametrize("raw", ["", "free", "Price on request", None])
    def test_raises_without_a_number(self, raw: str) -> None:
        with pytest.raises(ScraperError):
            parse_price(raw)  # type: ignore[arg-type]


class TestBooksToScrapeAdapter:
    def test_parses_name_and_price(self) -> None:
        adapter = BooksToScrapeAdapter()
        result = adapter.parse_html(
            load_fixture("books_toscrape_detail.html"), "https://example/book"
        )
        assert result.name == "A Light in the Attic"
        assert result.price == Decimal("51.77")
        assert result.currency == "GBP"
        assert result.url == "https://example/book"

    def test_missing_price_raises(self) -> None:
        adapter = BooksToScrapeAdapter()
        html = "<html><body><div class='product_main'><h1>Book</h1></div></body></html>"
        with pytest.raises(ScraperError, match="price"):
            adapter.parse_html(html, "https://example/x")


class TestScrapingCourseAdapter:
    def test_parses_name_and_price(self) -> None:
        adapter = ScrapingCourseAdapter()
        result = adapter.parse_html(
            load_fixture("scrapingcourse_detail.html"), "https://example/hoodie"
        )
        assert result.name == "Abominable Hoodie"
        assert result.price == Decimal("69.00")
        assert result.currency == "USD"

    def test_variable_product_takes_first_amount(self) -> None:
        """A price *range* (variable product) should yield the first amount."""

        adapter = ScrapingCourseAdapter()
        html = """
        <html><body>
          <h1 class="product_title entry-title">Variable Tee</h1>
          <p class="price">
            <span class="woocommerce-Price-amount amount"><bdi>$18.00</bdi></span>
            &ndash;
            <span class="woocommerce-Price-amount amount"><bdi>$24.00</bdi></span>
          </p>
        </body></html>
        """
        result = adapter.parse_html(html, "https://example/tee")
        assert result.price == Decimal("18.00")


class TestAdapterRegistry:
    def test_known_ids_are_registered(self) -> None:
        assert set(ADAPTERS) == {"books_toscrape", "scrapingcourse"}

    def test_get_adapter_returns_instance(self) -> None:
        assert isinstance(get_adapter("books_toscrape"), BooksToScrapeAdapter)

    def test_get_adapter_unknown_raises(self) -> None:
        with pytest.raises(ScraperError, match="Unknown site adapter"):
            get_adapter("nope")
