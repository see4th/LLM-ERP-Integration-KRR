"""Consistent number and date text for pages, reports and assistant answers."""

from __future__ import annotations

import math

import pandas as pd

NOT_AVAILABLE = "Not available"


def _missing(value: object) -> bool:
    return value is None or (isinstance(value, float) and math.isnan(value)) or value is pd.NaT


def money(value: float | None, symbol: str = "$", decimals: int = 0) -> str:
    """1234.5 -> $1,234 (negative values keep the sign before the symbol)."""
    if _missing(value):
        return NOT_AVAILABLE
    sign = "-" if round(value, decimals) < 0 else ""
    return f"{sign}{symbol}{abs(value):,.{decimals}f}"


def compact_money(value: float | None, symbol: str = "$") -> str:
    """109846381 -> $109.85M, for KPI cards."""
    if _missing(value):
        return NOT_AVAILABLE
    sign, size = ("-" if value < 0 else ""), abs(value)
    for limit, suffix in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if size >= limit:
            return f"{sign}{symbol}{size / limit:,.2f}{suffix}"
    return f"{sign}{symbol}{size:,.2f}"


def number(value: float | None) -> str:
    return NOT_AVAILABLE if _missing(value) else f"{value:,.0f}"


def percent(value: float | None, signed: bool = False) -> str:
    if _missing(value):
        return NOT_AVAILABLE
    return f"{value:+.1f}%" if signed else f"{value:.1f}%"


def month_name(value: pd.Timestamp | None) -> str:
    return NOT_AVAILABLE if _missing(value) else f"{value:%B %Y}"


def day(value: pd.Timestamp) -> str:
    """30 May 2022, without a leading zero on any operating system."""
    return f"{value.day} {value:%B %Y}"
