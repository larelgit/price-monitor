"""price_monitor — a lightweight, config-driven price monitoring tool.

The package is organised into small, single-responsibility modules:

* :mod:`price_monitor.config`   — load & validate the YAML configuration.
* :mod:`price_monitor.scraper`  — base adapter + per-site scraping adapters.
* :mod:`price_monitor.storage`  — CSV price-history persistence.
* :mod:`price_monitor.notifier` — Telegram notifications via the Bot API.
* :mod:`price_monitor.monitor`  — orchestration that ties the pieces together.
"""

from __future__ import annotations

__version__ = "1.0.0"

__all__ = ["__version__"]
