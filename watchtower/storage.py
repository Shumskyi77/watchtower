"""SQLite history: deduplication by listing id and price-change events."""
from __future__ import annotations
import sqlite3
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from .models import Event, Listing

SCHEMA = """
CREATE TABLE IF NOT EXISTS listings (
  id TEXT PRIMARY KEY, title TEXT NOT NULL, url TEXT NOT NULL,
  price TEXT, location TEXT NOT NULL DEFAULT '', query TEXT NOT NULL DEFAULT '',
  first_seen TEXT NOT NULL, last_seen TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS price_history (
  id INTEGER PRIMARY KEY AUTOINCREMENT, listing_id TEXT NOT NULL REFERENCES listings(id),
  price TEXT, seen_at TEXT NOT NULL);
"""

def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

class Storage:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(self.path)
        self._db.row_factory = sqlite3.Row
        self._db.executescript(SCHEMA)

    def close(self) -> None: self._db.close()
    def __enter__(self): return self
    def __exit__(self, *exc): self.close()

    def record(self, listings: list[Listing]) -> list[Event]:
        """Upsert listings; return new / price_drop / price_rise events."""
        events: list[Event] = []
        now = _now()
        with self._db:
            for item in listings:
                row = self._db.execute("SELECT price FROM listings WHERE id=?", (item.id,)).fetchone()
                price = str(item.price) if item.price is not None else None
                if row is None:
                    self._db.execute(
                        "INSERT INTO listings VALUES (?,?,?,?,?,?,?,?)",
                        (item.id, item.title, item.url, price, item.location, item.query, now, now))
                    self._db.execute("INSERT INTO price_history(listing_id,price,seen_at) VALUES (?,?,?)",
                                     (item.id, price, now))
                    events.append(Event("new", item))
                    continue
                old = Decimal(row["price"]) if row["price"] is not None else None
                self._db.execute(
                    "UPDATE listings SET title=?,url=?,price=?,location=?,query=?,last_seen=? WHERE id=?",
                    (item.title, item.url, price, item.location, item.query, now, item.id))
                if old != item.price:
                    self._db.execute("INSERT INTO price_history(listing_id,price,seen_at) VALUES (?,?,?)",
                                     (item.id, price, now))
                    if old is not None and item.price is not None:
                        events.append(Event("price_drop" if item.price < old else "price_rise", item, old))
        return events

    def all_listings(self) -> list[dict]:
        rows = self._db.execute("SELECT * FROM listings ORDER BY last_seen DESC").fetchall()
        return [dict(r) for r in rows]

    def history(self) -> list[dict]:
        rows = self._db.execute(
            "SELECT h.listing_id,l.title,h.price,h.seen_at FROM price_history h "
            "JOIN listings l ON l.id=h.listing_id ORDER BY h.seen_at").fetchall()
        return [dict(r) for r in rows]
