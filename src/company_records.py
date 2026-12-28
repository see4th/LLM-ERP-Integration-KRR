"""Read the staff and purchasing files that belong to the sample company."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

EMPLOYEE_COLUMNS = ["employee_id", "job_title", "department", "hire_date", "hourly_rate", "vacation_hours",
                    "sick_leave_hours"]
PURCHASE_COLUMNS = ["purchase_id", "line_number", "order_date", "supplier", "status", "product_id", "product_name",
                    "quantity", "unit_price", "total", "received", "returned"]
_TEXT = {"employee_id": str, "purchase_id": str, "product_id": str}


def _read(path: Path, columns: list[str], date: str) -> pd.DataFrame:
    frame = pd.read_csv(path, dtype=_TEXT, encoding="utf-8")
    missing = [name for name in columns if name not in frame.columns]
    if missing:
        raise ValueError(f"{path.name} has no column {', '.join(missing)}.")
    frame[date] = pd.to_datetime(frame[date], format="%Y-%m-%d")
    if frame[columns].isna().any(axis=None):
        raise ValueError(f"{path.name} has empty values.")
    return frame[columns]


def read_employees(path: Path) -> pd.DataFrame:
    """Return one row per employee."""
    return _read(path, EMPLOYEE_COLUMNS, "hire_date")


def read_purchases(path: Path) -> pd.DataFrame:
    """Return one row per purchase order line."""
    return _read(path, PURCHASE_COLUMNS, "order_date")
