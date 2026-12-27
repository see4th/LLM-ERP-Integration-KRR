"""Load, inspect, validate and clean ERP transaction data."""

from __future__ import annotations

import io
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from typing import IO

import numpy as np
import pandas as pd

from src.schema import (
    COLUMN_TITLES, COLUMNS, NUMERIC_COLUMNS, REQUIRED_COLUMNS, TEXT_COLUMNS, UNKNOWN, canonical_name,
)

# Totals may differ from quantity x price by this much because of rounding.
TOTAL_TOLERANCE = 0.05


class DataValidationError(ValueError):
    """Raised when a file cannot be used, with a message suitable for the user."""


@dataclass
class CleaningReport:
    """What the cleaning step found and did."""

    rows_before: int
    rows_after: int = 0
    missing_before: dict[str, int] = field(default_factory=dict)
    outliers: dict[str, int] = field(default_factory=dict)
    actions: list[dict[str, object]] = field(default_factory=list)
    unused_columns: list[str] = field(default_factory=list)
    statistics_before: pd.DataFrame = field(default_factory=pd.DataFrame)
    statistics_after: pd.DataFrame = field(default_factory=pd.DataFrame)

    @property
    def rows_removed(self) -> int:
        return self.rows_before - self.rows_after

    def add(self, issue: str, rows: int, action: str) -> None:
        """Record an action, but only when it affected at least one row."""
        if rows:
            self.actions.append({"Issue": issue, "Rows": int(rows), "Action": action})


def read_csv(source: str | Path | IO[bytes]) -> pd.DataFrame:
    """Read a CSV file as text, detecting the encoding and the separator."""
    content = source.read() if hasattr(source, "read") else Path(source).read_bytes()
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = content.decode("cp1252", errors="replace")
    if not text.strip():
        raise DataValidationError("This file is empty.")
    header = text.lstrip().splitlines()[0]
    separator = max((",", ";", "\t", "|"), key=header.count)
    try:
        frame = pd.read_csv(io.StringIO(text), dtype=str, sep=separator)
    except (pd.errors.ParserError, pd.errors.EmptyDataError) as error:
        raise DataValidationError("This file is not a valid CSV file.") from error
    if frame.empty:
        raise DataValidationError("This file has column names but no rows.")
    return frame


def _open_sqlite(path: str | Path) -> sqlite3.Connection:
    return sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=ro", uri=True)


def list_sqlite_tables(path: str | Path) -> list[str]:
    """List the tables of a SQLite file, opened read-only."""
    connection = _open_sqlite(path)
    try:
        rows = connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name")
        return [row[0] for row in rows]
    except sqlite3.DatabaseError as error:
        raise DataValidationError("This file is not a valid SQLite database.") from error
    finally:
        connection.close()


def read_sqlite_table(path: str | Path, table: str) -> pd.DataFrame:
    """Read one table of a SQLite file. The name must be one the file really contains."""
    if table not in list_sqlite_tables(path):
        raise DataValidationError("That table does not exist in the database file.")
    connection = _open_sqlite(path)
    try:
        quoted = table.replace('"', '""')
        frame = pd.read_sql_query(f'SELECT * FROM "{quoted}"', connection)
    finally:
        connection.close()
    if frame.empty:
        raise DataValidationError("That table has no rows.")
    return frame


def standardise_columns(frame: pd.DataFrame) -> pd.DataFrame:
    """Rename the headers to the project's column names and check the required ones."""
    renamed = frame.rename(columns={column: canonical_name(column) for column in frame.columns})
    repeated = renamed.columns[renamed.columns.duplicated()].unique()
    repeated = [name for name in repeated if name in COLUMNS]
    if repeated:
        titles = ", ".join(COLUMN_TITLES[name] for name in repeated)
        raise DataValidationError(f"More than one column in the file means the same thing: {titles}.")
    missing = [COLUMN_TITLES[name] for name in REQUIRED_COLUMNS if name not in renamed.columns]
    if missing:
        raise DataValidationError(f"The file is missing required columns: {', '.join(missing)}.")
    return renamed


def _day_and_month_numbers(values: pd.Series) -> pd.DataFrame:
    """Return the first two numbers of dates written like 13/02/2024, one row per such date."""
    parts = values.dropna().astype(str).str.extract(r"^\s*(\d{1,2})[/.-](\d{1,2})[/.-]\d{2,4}\b").dropna()
    return parts.astype(int)


def day_comes_first(values: pd.Series) -> bool:
    """Decide for the whole column whether 03/02/2024 means 3 February or March 2.

    One date such as 13/02/2024 proves that the file writes the day first. Reading each
    date on its own would mix both orders without any warning.
    """
    parts = _day_and_month_numbers(values)
    day_first, month_first = parts[0].between(13, 31).any(), parts[1].between(13, 31).any()
    if day_first and month_first:
        raise DataValidationError("The order dates mix day/month and month/day. Write all dates as YYYY-MM-DD.")
    return bool(day_first)


def _to_dates(values: pd.Series) -> pd.Series:
    dates = pd.to_datetime(values, errors="coerce", format="mixed", dayfirst=day_comes_first(values), utc=True)
    # ISO dates are never affected by the day-first rule.
    iso = values.astype(str).str.match(r"\s*\d{4}-")
    dates = dates.where(~iso, pd.to_datetime(values.where(iso), errors="coerce", format="mixed", utc=True))
    return dates.dt.tz_convert(None).astype("datetime64[ns]").dt.normalize()


def convert_types(frame: pd.DataFrame) -> pd.DataFrame:
    """Convert to dates, numbers and trimmed text. Unreadable values become empty."""
    data = pd.DataFrame(index=frame.index)
    for column in COLUMNS:
        values = frame[column] if column in frame.columns else pd.Series(None, index=frame.index, dtype=object)
        if column == "order_date":
            data[column] = _to_dates(values)
        elif column in NUMERIC_COLUMNS:
            numbers = pd.to_numeric(values, errors="coerce").astype("float64")
            data[column] = numbers.replace([np.inf, -np.inf], np.nan)
        else:
            text = values.astype("object").where(values.notna(), None)
            text = text.map(lambda value: " ".join(str(value).split()) if value is not None else None)
            data[column] = text.map(lambda value: value or None)
    return data


def count_outliers(values: pd.Series) -> int:
    """Count values outside 1.5 times the interquartile range."""
    values = values.dropna()
    if values.empty:
        return 0
    low, high = values.quantile([0.25, 0.75])
    margin = 1.5 * (high - low)
    return int(((values < low - margin) | (values > high + margin)).sum())


def descriptive_statistics(data: pd.DataFrame) -> pd.DataFrame:
    """Return count, mean, spread and quartiles for each numeric column with data."""
    columns = [name for name in NUMERIC_COLUMNS if name in data.columns and data[name].notna().any()]
    if not columns:
        return pd.DataFrame()
    return data[columns].describe().T.rename(index=COLUMN_TITLES).round(2)


def clean(frame: pd.DataFrame, today: pd.Timestamp | None = None) -> tuple[pd.DataFrame, CleaningReport]:
    """Clean raw transactions and return the clean data with a full report.

    Outliers are counted but never removed, because a very large order can be genuine.
    Unknown costs and stock levels stay empty: they are never replaced by a guess.
    """
    today = today or pd.Timestamp.today().normalize()
    named = standardise_columns(frame)
    report = CleaningReport(rows_before=len(frame))
    report.unused_columns = [str(column) for column in named.columns if column not in COLUMNS]
    data = convert_types(named)
    report.missing_before = {
        COLUMN_TITLES[name]: int(data[name].isna().sum()) for name in COLUMNS if name in named.columns
    }
    report.statistics_before = descriptive_statistics(data)

    written = _day_and_month_numbers(named["order_date"])
    order = "day/month/year" if day_comes_first(named["order_date"]) else "month/day/year"
    report.add("Dates not written as YYYY-MM-DD", len(written), f"Read as {order}")

    duplicated = data.duplicated(keep="first")
    # Identical lines inside one order can be genuine only if a line number tells them apart;
    # this format has none, so exact copies are treated as duplicates.
    report.add("Exact duplicate rows", duplicated.sum(), "Removed, first copy kept")
    data = data[~duplicated]

    def drop(condition: pd.Series, issue: str) -> None:
        nonlocal data
        report.add(issue, condition.sum(), "Removed")
        data = data[~condition]

    drop(data["order_id"].isna() | data["product_id"].isna(), "Missing order ID or product ID")
    drop(data["order_date"].isna(), "Missing or unreadable order date")
    drop(data["order_date"] > today, "Order date in the future")
    drop(data["quantity"].isna() | (data["quantity"] <= 0), "Missing, unreadable or non-positive quantity")
    drop(data["unit_price"].isna() | (data["unit_price"] < 0), "Missing, unreadable or negative unit price")
    data = data.copy()

    bad_discount = data["discount"].notna() & ~data["discount"].between(0, 1)
    report.add("Discount outside 0 to 1", bad_discount.sum(), "Treated as no discount")
    data.loc[bad_discount, "discount"] = 0.0
    data["discount"] = data["discount"].fillna(0.0)

    for column in ("cost", "stock_quantity", "reorder_point"):
        negative = data[column] < 0
        report.add(f"Negative {COLUMN_TITLES[column].lower()}", negative.sum(), "Set to unknown")
        data.loc[negative, column] = np.nan

    expected = (data["quantity"] * data["unit_price"] * (1 - data["discount"])).round(2)
    given = data["total_revenue"]
    wrong_total = given.notna() & ((given - expected).abs() > TOTAL_TOLERANCE)
    report.add("Total revenue does not match quantity x price", wrong_total.sum(), "Recalculated")
    if "total_revenue" in named.columns:
        report.add("Missing total revenue", given.isna().sum(), "Calculated from quantity x price")
    data["total_revenue"] = given.where(given.notna() & ~wrong_total, expected)
    data["profit"] = (data["total_revenue"] - data["cost"]).round(2)

    defaults = {"order_status": UNKNOWN, "product_category": UNKNOWN, "region": UNKNOWN,
                "supplier": UNKNOWN, "customer_id": UNKNOWN}
    for column, value in defaults.items():
        if column in named.columns:
            report.add(f"Missing {COLUMN_TITLES[column].lower()}", data[column].isna().sum(), f"Labelled '{value}'")
        data[column] = data[column].fillna(value)
    data["product_name"] = data["product_name"].fillna("Product " + data["product_id"].astype(str))

    if data.empty:
        raise DataValidationError("No valid rows are left after cleaning. Check the dates, quantities and prices.")

    report.outliers = {
        COLUMN_TITLES[name]: count_outliers(data[name]) for name in ("quantity", "unit_price", "total_revenue")
    }
    report.rows_after = len(data)
    report.statistics_after = descriptive_statistics(data)
    for column in TEXT_COLUMNS:
        data[column] = data[column].astype(str)
    return data.sort_values(["order_date", "order_id"], kind="stable").reset_index(drop=True), report
