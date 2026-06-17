# 🛒 Price Monitor

[![price-monitor](https://github.com/larelgit/price-monitor/actions/workflows/monitor.yml/badge.svg)](https://github.com/larelgit/price-monitor/actions/workflows/monitor.yml)
[![Python 3.12](https://img.shields.io/badge/python-3.12-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

> A lightweight, config-driven price tracker that scrapes product pages on a
> schedule, records a full price history, and pings you on **Telegram** the
> moment something gets cheaper. Runs free, forever, on GitHub Actions.

---

## Demo

![demo](docs/demo.gif)

> 📹 _The GIF shows a run detecting a price drop and the Telegram alert landing
> on a phone. See [`docs/README.md`](docs/README.md) for how it's recorded._

```text
$ python main.py
INFO  price_monitor.monitor | Starting run for 5 product(s)
INFO  price_monitor.monitor | DROP  A Light in the Attic: 63.77 → 51.77 (-18.8%)
INFO  price_monitor.monitor | OK    Tipping the Velvet: 53.74 (was 53.74)
INFO  price_monitor.monitor | TARGET Sharp Objects: 39.50 at/below target 40.00
INFO  price_monitor.monitor | Telegram notification sent to chat 123456789
```

---

## Features

- 📉 **Drop detection** — compares each scrape against the last recorded price
  and flags *strictly lower* prices, with the percentage change.
- 🎯 **Target prices** — optional per-product threshold; alerts when a price
  falls at or below your target.
- 🧩 **Pluggable adapters** — adding a new shop is a single small class; no
  parsing logic is hardcoded in the core.
- 🗂️ **Git-friendly history** — every observation is appended to a plain CSV
  that's committed back by CI, so your price history lives in the repo.
- 🔔 **Telegram alerts** — clean, batched, HTML-formatted messages via the Bot
  API (no heavyweight dependencies).
- 🤖 **Zero-ops scheduling** — a GitHub Actions cron runs it daily and
  auto-commits the updated CSV. No server required.
- 🛡️ **Resilient & polite** — realistic User-Agent, per-request timeouts,
  configurable delays, and one failing site never crashes the run.
- ✅ **Tested** — a fully offline pytest suite (HTML fixtures + mocked HTTP).

---

## Architecture

The codebase is split into small, single-responsibility modules. Data flows in
one direction; each step hands off to the next:

```
 config.yaml ──▶ config.py ──▶ monitor.py ──▶ scraper.py ──▶ (the web)
                                   │  ▲             │
                                   │  └─ ScrapeResult (name, price, currency)
                                   ▼
                              storage.py  ◀── append + last-price lookup
                                   │
                                   ▼
                              PriceChange  ──▶ notifier.py ──▶ Telegram
                              (drop? target?)
```

| Module        | Responsibility                                                    |
| ------------- | ----------------------------------------------------------------- |
| `config.py`   | Load & validate `config.yaml` into typed dataclasses.             |
| `scraper.py`  | `BaseAdapter` + one adapter per site. **This is the extension point.** |
| `storage.py`  | Append-only CSV persistence and "most recent price" lookups.      |
| `notifier.py` | Format batched alerts and send them via the Telegram Bot API.     |
| `monitor.py`  | Orchestrate: scrape → compare → store → notify. Owns drop logic.  |
| `main.py`     | Thin CLI wrapper (argparse, logging).                             |

### Adding a new site

Adapters self-register by their `id`, so supporting a new shop is genuinely one
class:

```python
class MyShopAdapter(BaseAdapter):
    id = "myshop"
    currency = "EUR"

    def parse(self, soup, url):
        name = self._require(soup.select_one("h1.title"), "product title", url)
        price = self._require(soup.select_one("span.price"), "price", url)
        return ScrapeResult(name, parse_price(price), self.currency, url)
```

Add it to the `ADAPTERS` registry tuple and reference `site: myshop` in your
config. Done.

---

## Tech stack

| Concern      | Choice                                                    |
| ------------ | --------------------------------------------------------- |
| Language     | Python 3.12                                               |
| Scraping     | `requests` + `beautifulsoup4` + `lxml` (static HTML only) |
| Storage      | Standard-library `csv` — a committed, diff-able file      |
| Money        | `decimal.Decimal` everywhere (never floats for prices)    |
| Notifications| Telegram Bot API over plain HTTP                          |
| Config       | `PyYAML`                                                  |
| Tests        | `pytest` (offline fixtures + mocked HTTP)                 |
| Scheduling   | GitHub Actions cron                                       |

No Selenium/Playwright — the targets are static pages, so the tool stays fast
and cheap to run in CI.

---

## Quick start

```bash
# 1. Clone & enter
git clone https://github.com/larelgit/price-monitor.git
cd price-monitor

# 2. Create a virtual environment & install
python3.12 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# 3. (Optional) point config.yaml at the products you care about

# 4. Run it
python main.py
```

On the first run every product is a "first sighting"; the price history CSV is
created at `data/price_history.csv`. Run it again later and it will report drops.

### CLI options

```bash
python main.py --help
python main.py --config config.yaml   # use a specific config file
python main.py --dry-run              # scrape + write CSV, but never send Telegram
python main.py --log-level DEBUG      # verbose logging
```

---

## Telegram setup

Notifications are optional — without credentials the tool still scrapes and
writes the CSV, logging a warning instead of sending.

To enable alerts:

1. **Create a bot.** In Telegram, message [@BotFather](https://t.me/BotFather),
   send `/newbot`, and follow the prompts. He'll give you a **bot token** like
   `123456789:AAExampleTokenStringHere`.
2. **Start a chat** with your new bot (press *Start*) so it's allowed to message
   you.
3. **Find your chat id.** Message [@userinfobot](https://t.me/userinfobot), or
   open `https://api.telegram.org/bot<YOUR_TOKEN>/getUpdates` after sending your
   bot a message and read `chat.id` from the JSON.
4. **Export the two environment variables:**

   ```bash
   export TELEGRAM_BOT_TOKEN="123456789:AAExampleTokenStringHere"
   export TELEGRAM_CHAT_ID="123456789"
   ```

Secrets are read **only** from the environment — they are never stored in the
config or committed to the repo.

---

## GitHub Actions

The workflow at [`.github/workflows/monitor.yml`](.github/workflows/monitor.yml)
does everything for you:

- ⏰ **Schedule** — runs daily at `08:00 UTC` (`cron: "0 8 * * *"`). It also runs
  on `workflow_dispatch` (the *Run workflow* button) and on every push to `main`.
- ✅ **Tests first** — a `test` job runs the full pytest suite; the `monitor` job
  only runs if tests pass.
- 💾 **Auto-commit** — after scraping, the job commits the updated
  `data/price_history.csv` back to the repo as `github-actions[bot]` (only when
  it actually changed, and with `[skip ci]` so it doesn't loop).

### Add your two secrets

In your repo: **Settings → Secrets and variables → Actions → New repository
secret**, and add:

| Secret name          | Value                          |
| -------------------- | ------------------------------ |
| `TELEGRAM_BOT_TOKEN` | your bot token from @BotFather |
| `TELEGRAM_CHAT_ID`   | your chat id                   |

The job needs `permissions: contents: write` to push the CSV; that's already
declared in the workflow.

---

## Configuration

Everything tracked lives in [`config.yaml`](config.yaml). Schema:

```yaml
settings:                         # all optional, sensible defaults shown
  csv_path: data/price_history.csv
  request_delay_seconds: 1.0      # polite pause between requests
  timeout_seconds: 15             # per-request HTTP timeout
  # user_agent: "Mozilla/5.0 ..." # override the default browser UA

products:                         # required, at least one
  - name: "A Light in the Attic"  # label used in alerts + the CSV
    site: books_toscrape          # adapter id (see table below)
    url: "https://books.toscrape.com/catalogue/a-light-in-the-attic_1000/index.html"
    target_price: 45.00           # optional: alert at/below this price

  - name: "Abominable Hoodie"
    site: scrapingcourse
    url: "https://www.scrapingcourse.com/ecommerce/product/abominable-hoodie/"
```

### Available adapters

| `site` id        | Site                                   | Currency |
| ---------------- | -------------------------------------- | -------- |
| `books_toscrape` | https://books.toscrape.com             | GBP      |
| `scrapingcourse` | https://www.scrapingcourse.com/ecommerce | USD    |

### Price-history CSV

`data/price_history.csv` is append-only with these columns:

```
timestamp, product_name, site, url, price, currency
```

A **drop** is flagged when the new price is *strictly lower* than the most
recent recorded price for that product. A **target** alert fires when a price is
at or below its configured `target_price`.

---

## Running tests

```bash
pip install -r requirements-dev.txt
pytest
```

The suite is **fully offline and deterministic** — adapter parsing is tested
against saved HTML fixtures in `tests/fixtures/`, and the Telegram call is
mocked, so no network access is required.

---

## Project layout

```
price-monitor/
├── price_monitor/
│   ├── config.py        # load & validate config.yaml
│   ├── scraper.py       # base adapter + per-site adapters  ← extension point
│   ├── storage.py       # CSV read/append + last-price lookup
│   ├── notifier.py      # Telegram send + message formatting
│   └── monitor.py       # orchestration + drop-detection logic
├── tests/               # pytest suite (offline fixtures + mocked HTTP)
├── data/
│   └── price_history.csv
├── .github/workflows/monitor.yml
├── config.yaml
├── main.py              # CLI entrypoint
└── requirements.txt
```

---

## Legal / ethics

This project ships pointed **only at sandbox sites built specifically for
scraping practice** — [books.toscrape.com](https://books.toscrape.com) and
[scrapingcourse.com](https://www.scrapingcourse.com/ecommerce/). They are safe,
legal targets with stable markup.

If you adapt it to a real store, **that's on you**: read and respect the site's
Terms of Service and `robots.txt`, keep request rates polite (the built-in
`request_delay_seconds` is there for a reason), and don't hammer servers.
Scraping real commercial sites may violate their terms — proceed at your own
risk.

---

## License

[MIT](LICENSE) — do what you like, no warranty.
