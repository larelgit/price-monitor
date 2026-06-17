"""Load and validate the YAML configuration.

The config is split into a ``settings`` block (HTTP politeness, file paths) and
a ``products`` list. Everything is parsed into typed dataclasses so the rest of
the code never touches raw dicts, and invalid configs fail fast with a clear
:class:`ConfigError` rather than a stack trace deep inside a scraper.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path

import yaml

from price_monitor.scraper import (
    ADAPTERS,
    DEFAULT_TIMEOUT_SECONDS,
    DEFAULT_USER_AGENT,
)


class ConfigError(Exception):
    """Raised when the configuration file is missing or invalid."""


@dataclass(frozen=True)
class Product:
    """A single tracked product."""

    name: str
    site: str
    url: str
    target_price: Decimal | None = None


@dataclass(frozen=True)
class Settings:
    """Global run settings with sensible defaults."""

    csv_path: str = "data/price_history.csv"
    request_delay_seconds: float = 1.0
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS
    user_agent: str = DEFAULT_USER_AGENT


@dataclass(frozen=True)
class Config:
    """The fully-parsed application configuration."""

    settings: Settings = field(default_factory=Settings)
    products: tuple[Product, ...] = ()


def _to_decimal(value: object, *, where: str) -> Decimal:
    """Coerce a YAML scalar to Decimal, going via ``str`` to avoid float drift."""

    try:
        return Decimal(str(value))
    except (InvalidOperation, TypeError) as exc:
        raise ConfigError(f"Invalid number for {where}: {value!r}") from exc


def _parse_product(raw: object, index: int) -> Product:
    """Validate and build a single :class:`Product` from raw YAML."""

    if not isinstance(raw, dict):
        raise ConfigError(f"products[{index}] must be a mapping, got {type(raw).__name__}")

    missing = [key for key in ("name", "site", "url") if not raw.get(key)]
    if missing:
        raise ConfigError(f"products[{index}] is missing required key(s): {', '.join(missing)}")

    site = str(raw["site"])
    if site not in ADAPTERS:
        valid = ", ".join(sorted(ADAPTERS))
        raise ConfigError(
            f"products[{index}] ({raw['name']!r}) uses unknown site {site!r}. "
            f"Valid adapters: {valid}"
        )

    target_raw = raw.get("target_price")
    target = (
        _to_decimal(target_raw, where=f"products[{index}].target_price")
        if target_raw is not None
        else None
    )

    return Product(
        name=str(raw["name"]),
        site=site,
        url=str(raw["url"]),
        target_price=target,
    )


def _parse_settings(raw: object) -> Settings:
    """Validate and build :class:`Settings`, falling back to defaults."""

    if raw is None:
        return Settings()
    if not isinstance(raw, dict):
        raise ConfigError("'settings' must be a mapping")

    defaults = Settings()
    return Settings(
        csv_path=str(raw.get("csv_path", defaults.csv_path)),
        request_delay_seconds=float(
            raw.get("request_delay_seconds", defaults.request_delay_seconds)
        ),
        timeout_seconds=float(raw.get("timeout_seconds", defaults.timeout_seconds)),
        user_agent=str(raw.get("user_agent", defaults.user_agent)),
    )


def load_config(path: str | Path) -> Config:
    """Load, parse and validate the configuration at ``path``."""

    config_path = Path(path)
    if not config_path.exists():
        raise ConfigError(f"Config file not found: {config_path}")

    try:
        raw = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:
        raise ConfigError(f"Could not parse YAML in {config_path}: {exc}") from exc

    if not isinstance(raw, dict):
        raise ConfigError("Top-level config must be a mapping")

    raw_products = raw.get("products") or []
    if not isinstance(raw_products, list) or not raw_products:
        raise ConfigError("Config must define a non-empty 'products' list")

    products = tuple(_parse_product(item, i) for i, item in enumerate(raw_products))
    return Config(settings=_parse_settings(raw.get("settings")), products=products)
