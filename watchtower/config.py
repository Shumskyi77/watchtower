"""Load and validate Watchtower's YAML configuration."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import yaml

from .fetcher import DEFAULT_USER_AGENTS


class ConfigError(ValueError):
    """Raised when the configuration file is missing or invalid."""


@dataclass(frozen=True, slots=True)
class QueryConfig:
    name: str
    query: str
    max_price: Decimal | None = None


@dataclass(frozen=True, slots=True)
class TelegramConfig:
    enabled: bool = True
    bot_token: str | None = None
    chat_id: str | None = None


@dataclass(frozen=True, slots=True)
class RequestConfig:
    min_delay_seconds: float = 4.0
    max_delay_seconds: float = 9.0
    timeout_seconds: float = 20.0
    user_agents: tuple[str, ...] = DEFAULT_USER_AGENTS


@dataclass(frozen=True, slots=True)
class Config:
    queries: tuple[QueryConfig, ...]
    interval_minutes: float
    max_price: Decimal | None
    database_path: Path
    export_path: Path
    telegram: TelegramConfig
    request: RequestConfig = field(default_factory=RequestConfig)


def _decimal_or_none(value: Any, field_name: str) -> Decimal | None:
    if value is None:
        return None
    if isinstance(value, bool):
        raise ConfigError(f"{field_name} must be a number")
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ConfigError(f"{field_name} must be a number") from exc
    if not number.is_finite() or number < 0:
        raise ConfigError(f"{field_name} must be zero or greater")
    return number


def _float_value(
    value: Any,
    field_name: str,
    *,
    default: float | None = None,
) -> float:
    if value is None:
        if default is not None:
            return default
        raise ConfigError(f"{field_name} is required")
    if isinstance(value, bool):
        raise ConfigError(f"{field_name} must be a number")
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ConfigError(f"{field_name} must be a number") from exc
    if number != number or number in {float("inf"), float("-inf")}:
        raise ConfigError(f"{field_name} must be a finite number")
    return number


def _path_value(value: Any, field_name: str, base_dir: Path) -> Path:
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"{field_name} must be a non-empty path")
    path = Path(value.strip()).expanduser()
    if not path.is_absolute():
        path = base_dir / path
    return path


def load_config(path: str | Path) -> Config:
    config_path = Path(path).expanduser()
    try:
        text = config_path.read_text(encoding="utf-8")
    except OSError as exc:
        reason = exc.strerror or exc.__class__.__name__
        raise ConfigError(f"cannot read {config_path}: {reason}") from exc

    try:
        raw = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise ConfigError(f"invalid YAML in {config_path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise ConfigError("config root must be a mapping")

    base_dir = config_path.resolve().parent

    queries_raw = raw.get("queries")
    if not isinstance(queries_raw, list) or not queries_raw:
        raise ConfigError("queries must be a non-empty list")

    global_max_price = _decimal_or_none(raw.get("max_price"), "max_price")
    queries: list[QueryConfig] = []
    for index, item in enumerate(queries_raw, start=1):
        if not isinstance(item, dict):
            raise ConfigError(f"queries[{index}] must be a mapping")
        term = item.get("query")
        if not isinstance(term, str) or not term.strip():
            raise ConfigError(f"queries[{index}].query must be a non-empty string")
        term = term.strip()

        name_raw = item.get("name")
        if name_raw is None or (isinstance(name_raw, str) and not name_raw.strip()):
            name = term
        elif isinstance(name_raw, str):
            name = name_raw.strip()
        else:
            raise ConfigError(f"queries[{index}].name must be a string")

        max_price = global_max_price
        if item.get("max_price") is not None:
            max_price = _decimal_or_none(
                item.get("max_price"), f"queries[{index}].max_price"
            )
        queries.append(QueryConfig(name=name, query=term, max_price=max_price))

    interval_minutes = _float_value(
        raw.get("interval_minutes"),
        "interval_minutes",
        default=30.0,
    )
    if interval_minutes <= 0:
        raise ConfigError("interval_minutes must be greater than 0")

    request_raw = raw.get("request") or {}
    if not isinstance(request_raw, dict):
        raise ConfigError("request must be a mapping")

    min_delay = _float_value(
        request_raw.get("min_delay_seconds"),
        "request.min_delay_seconds",
        default=4.0,
    )
    max_delay = _float_value(
        request_raw.get("max_delay_seconds"),
        "request.max_delay_seconds",
        default=9.0,
    )
    timeout = _float_value(
        request_raw.get("timeout_seconds"),
        "request.timeout_seconds",
        default=20.0,
    )
    if min_delay < 1.0:
        raise ConfigError(
            "request.min_delay_seconds must be at least 1 second to keep polling polite"
        )
    if max_delay < min_delay:
        raise ConfigError(
            "request.max_delay_seconds must be >= request.min_delay_seconds"
        )
    if timeout <= 0:
        raise ConfigError("request.timeout_seconds must be greater than 0")

    agents_raw = request_raw.get("user_agents")
    if agents_raw is None:
        user_agents = DEFAULT_USER_AGENTS
    elif (
        isinstance(agents_raw, list)
        and agents_raw
        and all(isinstance(agent, str) and agent.strip() for agent in agents_raw)
    ):
        user_agents = tuple(agent.strip() for agent in agents_raw)
    else:
        raise ConfigError("request.user_agents must be a non-empty list of strings")

    telegram_raw = raw.get("telegram") or {}
    if not isinstance(telegram_raw, dict):
        raise ConfigError("telegram must be a mapping")
    enabled_raw = telegram_raw.get("enabled", True)
    if not isinstance(enabled_raw, bool):
        raise ConfigError("telegram.enabled must be true or false")

    token_raw = os.environ.get("TELEGRAM_BOT_TOKEN") or telegram_raw.get("bot_token")
    chat_raw = os.environ.get("TELEGRAM_CHAT_ID") or telegram_raw.get("chat_id")
    bot_token = str(token_raw).strip() if token_raw is not None else ""
    chat_id = str(chat_raw).strip() if chat_raw is not None else ""

    database_path = _path_value(
        raw.get("database", "watchtower.db"), "database", base_dir
    )
    export_path = _path_value(
        raw.get("export", "watchtower.xlsx"), "export", base_dir
    )

    return Config(
        queries=tuple(queries),
        interval_minutes=interval_minutes,
        max_price=global_max_price,
        database_path=database_path,
        export_path=export_path,
        telegram=TelegramConfig(
            enabled=enabled_raw,
            bot_token=bot_token or None,
            chat_id=chat_id or None,
        ),
        request=RequestConfig(
            min_delay_seconds=min_delay,
            max_delay_seconds=max_delay,
            timeout_seconds=timeout,
            user_agents=user_agents,
        ),
    )
