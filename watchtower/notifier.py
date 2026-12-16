"""Telegram alert formatting and delivery."""

from __future__ import annotations

import html
import logging

import httpx

from .config import TelegramConfig
from .models import Event, format_price

log = logging.getLogger(__name__)

TELEGRAM_API = "https://api.telegram.org"


def _truncate(text: str, limit: int = 300) -> str:
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"


def format_alert(event: Event) -> str:
    """Build a Polish HTML message for a new listing or a price drop."""
    listing = event.listing
    url = html.escape(listing.url, quote=True)
    title = html.escape(_truncate(listing.title))

    if event.kind == "new":
        lines = [
            "<b>Nowa oferta w Watchtower</b>",
            f'<a href="{url}">{title}</a>',
            f"Cena: {html.escape(format_price(listing.price))}",
        ]
    elif event.kind == "price_drop":
        old_price = event.old_price
        change = ""
        if old_price is not None and listing.price is not None and old_price > 0:
            percent = (old_price - listing.price) / old_price * 100
            change = f" (-{percent:.0f}%)"
        lines = [
            "<b>Spadek ceny w Watchtower</b>",
            f'<a href="{url}">{title}</a>',
            (
                f"Cena: z {html.escape(format_price(old_price))}"
                f" na {html.escape(format_price(listing.price))}{change}"
            ),
        ]
    else:
        return ""

    if listing.location:
        lines.append(f"Lokalizacja: {html.escape(listing.location)}")
    if listing.query:
        lines.append(f"Zapytanie: {html.escape(listing.query)}")
    return "\n".join(lines)


class TelegramNotifier:
    def __init__(
        self,
        *,
        bot_token: str | None = None,
        chat_id: str | None = None,
        enabled: bool = True,
        timeout_seconds: float = 10.0,
    ) -> None:
        self._token = (bot_token or "").strip()
        self._chat_id = (chat_id or "").strip()
        self._enabled = enabled
        self._timeout = timeout_seconds
        self._warned = False

    @classmethod
    def from_config(cls, config: TelegramConfig) -> "TelegramNotifier":
        return cls(
            bot_token=config.bot_token,
            chat_id=config.chat_id,
            enabled=config.enabled,
        )

    @property
    def active(self) -> bool:
        return self._enabled and bool(self._token) and bool(self._chat_id)

    def _warn_once(self) -> None:
        if self._warned:
            return
        self._warned = True
        log.warning(
            "Telegram alerts are enabled but credentials are missing; "
            "set telegram.bot_token/chat_id or TELEGRAM_BOT_TOKEN/TELEGRAM_CHAT_ID. Skipping alert."
        )

    async def notify(self, event: Event) -> bool:
        if not event.is_alert:
            return False
        text = format_alert(event)
        if not text:
            return False

        if not self._enabled:
            return False
        if not self.active:
            self._warn_once()
            return False

        url = f"{TELEGRAM_API}/bot{self._token}/sendMessage"
        payload = {
            "chat_id": self._chat_id,
            "text": text,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }
        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                response = await client.post(url, json=payload)
        except httpx.HTTPError as exc:
            log.error("Telegram request failed: %s", exc.__class__.__name__)
            return False

        try:
            body = response.json()
        except ValueError:
            body = {}
        if response.status_code == 200 and isinstance(body, dict) and body.get("ok") is True:
            return True

        description = ""
        if isinstance(body, dict):
            description = str(body.get("description") or "unknown error")[:200]
        log.error("Telegram alert failed: HTTP %s, %s", response.status_code, description)
        return False
