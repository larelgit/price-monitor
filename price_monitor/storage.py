"""CSV-backed price-history storage.

The history is a plain, append-only CSV so it diffs cleanly in git and can be
committed back to the repo by CI. Each row is one observation of one product at
one point in time.
"""

from __future__ import annotations

import csv
import logging
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

logger = logging.getLogger(__name__)

#: CSV column order. Kept stable so existing history files stay readable.
CSV_FIELDS: tuple[str, ...] = (
    "timestamp",
    "product_name",
    "site",
    "url",
    "price",
    "currency",
)


def utc_now_iso() -> str:
    """Return the current UTC time as an ISO-8601 string (seconds precision)."""

    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


@dataclass(frozen=True)
class PriceRecord:
    """A single price observation — one row of the history CSV."""

    timestamp: str
    product_name: str
    site: str
    url: str
    price: Decimal
    currency: str

    def as_row(self) -> dict[str, str]:
        """Serialise to a CSV-writable mapping of strings."""

        row = asdict(self)
        row["price"] = format(self.price, "f")  # plain decimal, no sci-notation
        return row

    @classmethod
    def from_row(cls, row: dict[str, str]) -> "PriceRecord":
        """Build a record from a CSV row (inverse of :meth:`as_row`)."""

        return cls(
            timestamp=row["timestamp"],
            product_name=row["product_name"],
            site=row["site"],
            url=row["url"],
            price=Decimal(row["price"]),
            currency=row["currency"],
        )


class PriceHistoryStore:
    """Read/append access to the price-history CSV file."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def _ensure_header(self) -> None:
        """Create the parent dir and write the header row if the file is new."""

        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists() or self.path.stat().st_size == 0:
            with self.path.open("w", newline="", encoding="utf-8") as fh:
                csv.DictWriter(fh, fieldnames=CSV_FIELDS).writeheader()

    def all_records(self) -> list[PriceRecord]:
        """Return every record in file order (oldest first). Empty if missing."""

        if not self.path.exists():
            return []
        with self.path.open("r", newline="", encoding="utf-8") as fh:
            return [PriceRecord.from_row(row) for row in csv.DictReader(fh)]

    def append(self, record: PriceRecord) -> None:
        """Append a single observation, creating the file/header if needed."""

        self._ensure_header()
        with self.path.open("a", newline="", encoding="utf-8") as fh:
            csv.DictWriter(fh, fieldnames=CSV_FIELDS).writerow(record.as_row())
        logger.debug(
            "Recorded %s = %s %s", record.product_name, record.price, record.currency
        )

    def last_price(self, product_name: str, url: str | None = None) -> PriceRecord | None:
        """Return the most recent prior observation for a product, or ``None``.

        A product is identified by its ``product_name``; when ``url`` is given it
        must also match, so re-pointing a tracked product at a new URL correctly
        starts a fresh history rather than comparing against the old page.
        """

        latest: PriceRecord | None = None
        for record in self.all_records():
            if record.product_name != product_name:
                continue
            if url is not None and record.url != url:
                continue
            latest = record  # file is chronological, so the last match wins
        return latest
