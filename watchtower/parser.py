"""Parse OLX.pl search results HTML into Listing objects."""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from urllib.parse import urljoin, urlsplit, urlunsplit

from bs4 import BeautifulSoup
from bs4.element import Tag

from .models import Listing

PRICE_RE = re.compile(
    r"(\d[\d\s\u00a0\u202f]*(?:[.,]\d{1,2})?)\s*(?:zł|PLN)",
    re.IGNORECASE,
)
SLUG_ID_RE = re.compile(r"-ID([A-Za-z0-9]+)\.html$", re.IGNORECASE)
ANY_SLUG_ID_RE = re.compile(r"-([A-Za-z0-9]+)\.html$")
DATE_ONLY_RE = re.compile(
    r"^(?:dzisiaj|dziś|wczoraj)(?:\s|$)"
    r"|^\d{1,2}\s+(?:stycznia|lutego|marca|kwietnia|maja|czerwca|lipca"
    r"|sierpnia|września|października|listopada|grudnia)\b",
    re.IGNORECASE,
)

_TITLE_SELECTORS = (
    '[data-cy="ad-card-title"] h4',
    '[data-cy="ad-card-title"] h6',
    "h4",
    "h6",
    '[data-cy="ad-card-title"]',
)
_LOCATION_SELECTORS = (
    '[data-testid="location-date"]',
    '[data-cy="location-date"]',
)
_PRICE_SELECTORS = (
    '[data-testid="ad-price"]',
    '[data-cy="ad-price"]',
)


def clean_text(value: str | None) -> str:
    if not value:
        return ""
    return " ".join(value.replace("\xa0", " ").split())


def parse_price(text: str | None) -> Decimal | None:
    """Extract a PLN price from an OLX price label."""
    cleaned = clean_text(text)
    if not cleaned:
        return None
    if "za darmo" in cleaned.lower():
        return Decimal("0")

    match = PRICE_RE.search(cleaned)
    if not match:
        return None

    amount = re.sub(r"[\s\u00a0\u202f]", "", match.group(1))
    if "," in amount:
        amount = amount.replace(",", ".")
    try:
        return Decimal(amount)
    except InvalidOperation:
        return None


def _find_cards(soup: BeautifulSoup) -> list[Tag]:
    cards = soup.find_all(attrs={"data-cy": "l-card"})
    if not cards:
        cards = soup.select('[data-testid="l-card"]')
    if not cards:
        candidates = soup.find_all(attrs={"data-id": True})
        cards = [
            card
            for card in candidates
            if card.select_one("a[href]") and card.find(["h4", "h6", "h3"])
        ]
    return list(cards)


def _find_link(card: Tag, base_url: str) -> str:
    links = card.find_all("a", href=True)
    chosen: str | None = None
    for link in links:
        href = str(link["href"])
        if "/d/" in href or ".html" in href:
            chosen = href
            break
    if chosen is None and links:
        chosen = str(links[0]["href"])
    if not chosen:
        return ""

    absolute = urljoin(base_url, chosen)
    parts = urlsplit(absolute)
    if parts.scheme not in {"http", "https"} or not parts.netloc:
        return ""
    return urlunsplit((parts.scheme, parts.netloc, parts.path, parts.query, ""))


def _find_id(card: Tag, url: str) -> str:
    data_id = card.get("data-id")
    if data_id:
        value = str(data_id).strip()
        if value:
            return value

    if not url:
        return ""
    path = urlsplit(url).path
    slug_match = SLUG_ID_RE.search(path)
    if slug_match:
        return slug_match.group(1)
    fallback_match = ANY_SLUG_ID_RE.search(path)
    if fallback_match:
        return fallback_match.group(1)
    return ""


def _find_title(card: Tag) -> str:
    for selector in _TITLE_SELECTORS:
        element = card.select_one(selector)
        if element:
            title = clean_text(element.get_text(" "))
            if title:
                return title
    return ""


def _find_location(card: Tag) -> str:
    raw = ""
    for selector in _LOCATION_SELECTORS:
        element = card.select_one(selector)
        if element:
            raw = clean_text(element.get_text(" "))
            if raw:
                break
    if not raw:
        return ""

    candidate = re.split(r"\s[-–—]\s", raw, maxsplit=1)[0].strip()
    if not candidate or DATE_ONLY_RE.match(candidate):
        return ""
    return candidate


def _find_price(card: Tag) -> Decimal | None:
    for selector in _PRICE_SELECTORS:
        element = card.select_one(selector)
        if element:
            price = parse_price(element.get_text(" "))
            if price is not None:
                return price

    for element in card.find_all(["p", "span"]):
        text = element.get_text(" ")
        lowered = text.lower()
        if "zł" in lowered or "za darmo" in lowered:
            price = parse_price(text)
            if price is not None:
                return price
    return None


def parse_search(
    html: str,
    base_url: str = "https://www.olx.pl",
    query: str = "",
) -> list[Listing]:
    """Parse an OLX search results page.

    Malformed cards are skipped and duplicate listing ids are returned once.
    """
    if not html or not html.strip():
        return []

    soup = BeautifulSoup(html, "html.parser")
    listings: list[Listing] = []
    seen: set[str] = set()

    for card in _find_cards(soup):
        url = _find_link(card, base_url)
        if not url:
            continue
        listing_id = _find_id(card, url)
        if not listing_id or listing_id in seen:
            continue
        title = _find_title(card)
        if not title:
            continue

        listing = Listing(
            id=listing_id,
            title=title,
            url=url,
            price=_find_price(card),
            location=_find_location(card),
            query=query,
        )
        seen.add(listing_id)
        listings.append(listing)

    return listings
