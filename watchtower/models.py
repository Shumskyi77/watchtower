"""Core data types shared by the monitor, storage, notifier and exporter."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True, slots=True)
class Listing:
    id: str
    title: str
    url: str
    price: Decimal | None
    location: str = ""
    query: str = ""


@dataclass(frozen=True, slots=True)
class Event:
    kind: str
    listing: Listing
    old_price: Decimal | None = None

    @property
    def is_alert(self) -> bool:
        return self.kind in {"new", "price_drop"}


def format_price(price: Decimal | None) -> str:
    if price is None:
        return "brak ceny"
    if price == price.to_integral_value():
        whole = f"{int(price):,}".replace(",", " ")
        return f"{whole} zł"
    formatted = f"{price:,.2f}".replace(",", " ").replace(".", ",")
    return f"{formatted} zł"
