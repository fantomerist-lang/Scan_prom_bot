from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def load_dotenv(path: str = ".env") -> None:
    env_path = Path(path)
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def _optional_int(value: str | None) -> int | None:
    if not value:
        return None
    try:
        return int(value)
    except ValueError as error:
        raise RuntimeError("SCAN_PROM_ADMIN_CHAT_ID must be an integer") from error


def _positive_int(name: str, default: str) -> int:
    try:
        value = int(os.getenv(name, default))
    except ValueError as error:
        raise RuntimeError(f"{name} must be an integer") from error
    if value <= 0:
        raise RuntimeError(f"{name} must be greater than zero")
    return value


def _non_negative_float(name: str, default: str) -> float:
    try:
        value = float(os.getenv(name, default))
    except ValueError as error:
        raise RuntimeError(f"{name} must be a number") from error
    if value < 0:
        raise RuntimeError(f"{name} must be zero or greater")
    return value


def _positive_float(name: str, default: str) -> float:
    value = _non_negative_float(name, default)
    if value <= 0:
        raise RuntimeError(f"{name} must be greater than zero")
    return value


@dataclass(frozen=True)
class Config:
    telegram_token: str
    admin_chat_id: int | None
    setup_key: str
    database_path: str
    max_catalog_pages: int
    max_products: int
    request_delay_seconds: float
    request_timeout_seconds: float


def get_config() -> Config:
    load_dotenv()
    token = os.getenv("SCAN_PROM_BOT_TOKEN", "").strip()
    if not token:
        raise RuntimeError("SCAN_PROM_BOT_TOKEN is not set")

    admin_chat_id = _optional_int(os.getenv("SCAN_PROM_ADMIN_CHAT_ID"))
    setup_key = os.getenv("SCAN_PROM_SETUP_KEY", "").strip()
    if admin_chat_id is None and (not setup_key or setup_key == "change-me"):
        raise RuntimeError(
            "Set SCAN_PROM_ADMIN_CHAT_ID or choose a private SCAN_PROM_SETUP_KEY"
        )

    return Config(
        telegram_token=token,
        admin_chat_id=admin_chat_id,
        setup_key=setup_key,
        database_path=os.getenv(
            "SCAN_PROM_DATABASE_PATH", "data/scan_prom_bot.db"
        ).strip(),
        max_catalog_pages=_positive_int("SCAN_PROM_MAX_CATALOG_PAGES", "1000"),
        max_products=_positive_int("SCAN_PROM_MAX_PRODUCTS", "25000"),
        request_delay_seconds=_non_negative_float(
            "SCAN_PROM_REQUEST_DELAY_SECONDS", "0.35"
        ),
        request_timeout_seconds=_positive_float(
            "SCAN_PROM_REQUEST_TIMEOUT_SECONDS", "25"
        ),
    )
