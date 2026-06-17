"""Scraping layer: a small base adapter plus one adapter per supported site.

Adding support for a new shop means writing a single :class:`BaseAdapter`
subclass that knows how to pull a product *name* and *price* out of that site's
HTML — no other module needs to change. Adapters register themselves in
:data:`ADAPTERS` via their ``id`` so the rest of the app can look one up by the
string used in ``config.yaml``.

Network access (:meth:`BaseAdapter.fetch`) is deliberately separated from HTML
parsing (:meth:`BaseAdapter.parse`) so the parsing logic can be unit-tested
fully offline against saved fixtures.
"""

from __future__ import annotations

import logging
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

import requests
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

# A realistic desktop User-Agent. Some demo stacks reject the default
# python-requests UA, so we always present a browser-like identity.
DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)
DEFAULT_TIMEOUT_SECONDS = 15.0

# Matches the first money-like number in a string, e.g. "£1,299.00" -> "1,299.00".
_PRICE_RE = re.compile(r"\d[\d,]*\.?\d*")


class ScraperError(Exception):
    """Raised when a page cannot be fetched or a price cannot be parsed."""


@dataclass(frozen=True)
class ScrapeResult:
    """The outcome of scraping a single product page."""

    name: str
    price: Decimal
    currency: str
    url: str


def parse_price(text: str) -> Decimal:
    """Extract a :class:`~decimal.Decimal` price from a raw price string.

    Handles currency symbols and thousands separators, e.g. ``"£1,299.00"``
    and ``"$69.00"`` both parse correctly. Raises :class:`ScraperError` if no
    numeric value can be found.
    """

    match = _PRICE_RE.search(text or "")
    if match is None:
        raise ScraperError(f"No numeric price found in {text!r}")
    normalised = match.group(0).replace(",", "")
    try:
        return Decimal(normalised)
    except InvalidOperation as exc:  # pragma: no cover - defensive
        raise ScraperError(f"Could not parse price from {text!r}") from exc


class BaseAdapter(ABC):
    """Base class for all site adapters.

    Subclasses set the class attributes :attr:`id` and :attr:`currency` and
    implement :meth:`parse`. Everything else (HTTP, error wrapping) is shared.
    """

    #: Stable identifier referenced from ``config.yaml`` (``site:`` field).
    id: str = ""
    #: ISO-4217 currency code for prices on this site.
    currency: str = ""

    def __init__(
        self,
        session: requests.Session | None = None,
        *,
        user_agent: str = DEFAULT_USER_AGENT,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
    ) -> None:
        self.session = session or requests.Session()
        self.user_agent = user_agent
        self.timeout = timeout

    def fetch(self, url: str) -> BeautifulSoup:
        """Fetch ``url`` and return parsed HTML.

        Always sends a realistic User-Agent and enforces a request timeout.
        """

        try:
            response = self.session.get(
                url,
                headers={"User-Agent": self.user_agent},
                timeout=self.timeout,
            )
            response.raise_for_status()
        except requests.RequestException as exc:
            raise ScraperError(f"Request to {url} failed: {exc}") from exc
        # Pass raw bytes (not response.text) so BeautifulSoup/lxml sniff the
        # real charset from the document; requests otherwise defaults to
        # latin-1 when the server omits one, mojibaking symbols like "£".
        return BeautifulSoup(response.content, "lxml")

    @abstractmethod
    def parse(self, soup: BeautifulSoup, url: str) -> ScrapeResult:
        """Extract a :class:`ScrapeResult` from already-parsed HTML."""

    def parse_html(self, html: str, url: str) -> ScrapeResult:
        """Parse a raw HTML string. Convenience used by offline tests."""

        return self.parse(BeautifulSoup(html, "lxml"), url)

    def scrape(self, url: str) -> ScrapeResult:
        """Fetch ``url`` and parse it into a :class:`ScrapeResult`."""

        logger.debug("Scraping %s via %s adapter", url, self.id)
        return self.parse(self.fetch(url), url)

    @staticmethod
    def _require(value: object | None, what: str, url: str) -> str:
        """Return stripped text from a selector hit, or raise if missing."""

        if value is None:
            raise ScraperError(f"Could not find {what} on {url}")
        text = value.get_text(strip=True) if hasattr(value, "get_text") else str(value)
        if not text:
            raise ScraperError(f"Empty {what} on {url}")
        return text


class BooksToScrapeAdapter(BaseAdapter):
    """Adapter for https://books.toscrape.com/ product pages (GBP)."""

    id = "books_toscrape"
    currency = "GBP"

    def parse(self, soup: BeautifulSoup, url: str) -> ScrapeResult:
        name = self._require(soup.select_one("div.product_main h1"), "product title", url)
        price_text = self._require(soup.select_one("p.price_color"), "price", url)
        return ScrapeResult(
            name=name,
            price=parse_price(price_text),
            currency=self.currency,
            url=url,
        )


class ScrapingCourseAdapter(BaseAdapter):
    """Adapter for https://www.scrapingcourse.com/ecommerce/ products (USD).

    The site is a standard WooCommerce theme; the product detail page keeps the
    canonical price inside ``p.price`` (variable products may list a range, in
    which case we take the first amount).
    """

    id = "scrapingcourse"
    currency = "USD"

    def parse(self, soup: BeautifulSoup, url: str) -> ScrapeResult:
        name = self._require(soup.select_one("h1.product_title"), "product title", url)
        price_text = self._require(
            soup.select_one("p.price .woocommerce-Price-amount"), "price", url
        )
        return ScrapeResult(
            name=name,
            price=parse_price(price_text),
            currency=self.currency,
            url=url,
        )


#: Registry of every available adapter, keyed by its ``id``.
ADAPTERS: dict[str, type[BaseAdapter]] = {
    adapter.id: adapter
    for adapter in (BooksToScrapeAdapter, ScrapingCourseAdapter)
}


def get_adapter(site_id: str, **kwargs: object) -> BaseAdapter:
    """Instantiate the adapter registered under ``site_id``.

    Raises :class:`ScraperError` with a helpful message listing valid ids if
    ``site_id`` is unknown.
    """

    try:
        adapter_cls = ADAPTERS[site_id]
    except KeyError:
        valid = ", ".join(sorted(ADAPTERS)) or "(none)"
        raise ScraperError(
            f"Unknown site adapter {site_id!r}. Available adapters: {valid}"
        ) from None
    return adapter_cls(**kwargs)  # type: ignore[arg-type]
