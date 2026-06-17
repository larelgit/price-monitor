#!/usr/bin/env python3
"""Command-line entrypoint for the price monitor.

Usage examples::

    python main.py                       # run with config.yaml
    python main.py --config other.yaml   # use a different config
    python main.py --dry-run             # scrape + store, log alerts, never send
    python main.py --log-level DEBUG     # verbose output
"""

from __future__ import annotations

import argparse
import logging
import sys

from price_monitor.config import ConfigError
from price_monitor.monitor import run_from_path


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="price-monitor",
        description="Scrape product prices, record history, and alert on drops.",
    )
    parser.add_argument(
        "-c",
        "--config",
        default="config.yaml",
        help="Path to the YAML config file (default: config.yaml).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Scrape and write the CSV but never send Telegram messages.",
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        help="Logging verbosity (default: INFO).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """Parse arguments, configure logging and run a single monitoring pass."""

    args = _build_parser().parse_args(argv)

    logging.basicConfig(
        level=getattr(logging, args.log_level),
        format="%(asctime)s %(levelname)-7s %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    try:
        alerts = run_from_path(args.config, dry_run=args.dry_run)
    except ConfigError as exc:
        logging.getLogger("price_monitor").error("Configuration error: %s", exc)
        return 2

    logging.getLogger("price_monitor").info(
        "Run complete: %d alert(s) detected.", len(alerts)
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
