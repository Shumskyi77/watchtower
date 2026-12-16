# Watchtower — OLX.pl listing monitor

Watchtower watches OLX.pl search results, detects new listings and price drops,
sends Telegram alerts, keeps price history in SQLite and exports to Excel.
Queries, price cap and polling interval live in a YAML config.

## Stack

Python 3.11 · httpx · BeautifulSoup · PyYAML · SQLite · openpyxl

## Quick start

```bash
python3.11 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp config.example.yaml config.yaml   # edit the queries
export TELEGRAM_BOT_TOKEN="..." TELEGRAM_CHAT_ID="..."
python -m watchtower check-once      # single pass
python -m watchtower run             # loop every interval_minutes
python -m watchtower export          # writes watchtower.xlsx
```

Without Telegram credentials the monitor still runs and records history;
alerts are skipped with a warning.

## How it works

- Each configured query is fetched sequentially with a random 4–9 second pause
  and a rotating User-Agent — polite polling, not rate-limit evasion.
- Listings are deduplicated by OLX listing ID. A price drop is measured
  against the last known price for that listing.
- Every observation is stored in SQLite, so the full price history survives
  restarts and can be exported to Excel at any time.
- New listings and price drops trigger a Telegram alert with the title,
  price and link.

## Architecture

```
config.yaml ─> cli ─> fetcher (httpx, 4–9 s pauses, User-Agent rotation)
                      └> parser (BeautifulSoup, listing cards)
                           └> storage (SQLite: listings + price history)
                                ├> notifier (Telegram: new / price drop)
                                └> exporter (Excel: listings + history)
```

## Tests

```bash
python -m pytest
```

Parser tests run against a saved HTML fixture (`tests/fixtures/search.html`);
storage tests cover the `new` → `price_drop` event flow and the Excel export.
