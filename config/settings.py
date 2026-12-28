"""Application settings, read from environment variables or the .env file."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RAW_DATA_FILE = PROJECT_ROOT / "data" / "raw" / "erp_transactions.csv"
EMPLOYEES_FILE = PROJECT_ROOT / "data" / "raw" / "employees.csv"
PURCHASES_FILE = PROJECT_ROOT / "data" / "raw" / "purchase_orders.csv"
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
SAMPLE_DIR = PROJECT_ROOT / "data" / "sample"
DEFAULT_DATABASE_FILE = PROCESSED_DIR / "erp.db"

LOW_STOCK_METHODS = ("reorder_point", "threshold")

# Orders with these statuses are not counted as sales.
EXCLUDED_ORDER_STATUSES = ("Cancelled", "Canceled", "Rejected", "Returned", "Refunded")


@dataclass(frozen=True)
class Settings:
    """Validated configuration values used across the application."""

    database_url: str
    llm_api_key: str = ""
    llm_model: str = ""
    llm_base_url: str = ""
    llm_timeout_seconds: float = 30.0
    low_stock_method: str = "reorder_point"
    low_stock_threshold: int = 100
    currency_symbol: str = "$"

    @property
    def llm_configured(self) -> bool:
        """True when both an API key and a model name are present."""
        return bool(self.llm_api_key and self.llm_model)

    def __repr__(self) -> str:  # keep secrets out of logs and tracebacks
        return (
            f"Settings(llm_configured={self.llm_configured}, "
            f"low_stock_method={self.low_stock_method!r}, "
            f"low_stock_threshold={self.low_stock_threshold})"
        )


def _number(name: str, default: float, minimum: float) -> float:
    """Read a number from the environment and explain clearly when it is wrong."""
    text = os.getenv(name, "").strip()
    if not text:
        return default
    try:
        value = float(text)
    except ValueError as error:
        raise ValueError(f"{name} must be a number, but it is {text!r}.") from error
    if value < minimum:
        raise ValueError(f"{name} must be at least {minimum:g}.")
    return value


def load_settings() -> Settings:
    """Build the settings from .env and the environment."""
    load_dotenv(PROJECT_ROOT / ".env")
    method = os.getenv("LOW_STOCK_METHOD", "").strip() or "reorder_point"
    if method not in LOW_STOCK_METHODS:
        raise ValueError(f"LOW_STOCK_METHOD must be one of {', '.join(LOW_STOCK_METHODS)}.")
    return Settings(
        database_url=os.getenv("DATABASE_URL", "").strip()
        or f"sqlite:///{DEFAULT_DATABASE_FILE.as_posix()}",
        llm_api_key=os.getenv("LLM_API_KEY", "").strip(),
        llm_model=os.getenv("LLM_MODEL", "").strip(),
        llm_base_url=os.getenv("LLM_BASE_URL", "").strip(),
        llm_timeout_seconds=_number("LLM_TIMEOUT_SECONDS", 30.0, 1),
        low_stock_method=method,
        low_stock_threshold=int(_number("LOW_STOCK_THRESHOLD", 100, 0)),
        currency_symbol=os.getenv("CURRENCY_SYMBOL", "").strip() or "$",
    )
