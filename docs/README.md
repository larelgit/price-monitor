# docs/

This folder holds documentation assets for the project README.

## `demo.gif` — TODO (record me)

The main `README.md` references an animated demo at `docs/demo.gif`:

```markdown
![demo](docs/demo.gif)
```

That file does **not exist yet** — record it and drop it here. A good demo GIF
should show, in ~10–15 seconds:

1. A terminal running `python main.py` and scraping live prices.
2. A run that **detects a price drop** (use the simulation trick below).
3. The resulting **Telegram alert** arriving on a phone / desktop client.

### Easiest way to force a drop for the recording

The sandbox sites have stable prices, so simulate a higher *previous* price,
then run — the live (lower) price will register as a drop:

```bash
# 1. Seed history with a real run
python main.py

# 2. Inflate the recorded prices so the next run looks like a drop
python - <<'PY'
import csv
from decimal import Decimal
rows = list(csv.DictReader(open("data/price_history.csv")))
for r in rows:
    r["price"] = format(Decimal(r["price"]) + Decimal("12.00"), "f")
w = csv.DictWriter(open("data/price_history.csv", "w", newline=""), fieldnames=rows[0].keys())
w.writeheader(); w.writerows(rows)
PY

# 3. Record this run — it will detect drops and send a Telegram alert
python main.py
```

> Suggested tools: [`asciinema`](https://asciinema.org/) + `agg`, or
> [`peek`](https://github.com/phw/peek) / [`vhs`](https://github.com/charmbracelet/vhs)
> to capture the terminal as a GIF.
