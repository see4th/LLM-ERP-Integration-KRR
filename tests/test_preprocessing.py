import io
import sqlite3

import pandas as pd
import pytest

from config.settings import SAMPLE_DIR
from src.preprocessing import (
    DataValidationError, clean, count_outliers, list_sqlite_tables, read_csv, read_sqlite_table,
)


def issues(report) -> dict[str, int]:
    return {action["Issue"]: action["Rows"] for action in report.actions}


def test_clean_file_stays_unchanged(raw):
    data, report = clean(raw)
    assert (report.rows_before, report.rows_after, report.actions) == (5, 5, [])
    assert data["profit"].tolist() == [80, 30, 30, -30, 300]
    assert str(data["order_date"].dtype).startswith("datetime64")


@pytest.mark.parametrize("column, value, issue", [
    ("Order Date", "not a date", "Missing or unreadable order date"),
    ("Order Date", "2199-01-01", "Order date in the future"),
    ("Quantity", "three", "Missing, unreadable or non-positive quantity"),
    ("Quantity", "-2", "Missing, unreadable or non-positive quantity"),
    ("Quantity", "inf", "Missing, unreadable or non-positive quantity"),
    ("Unit Price", "-5", "Missing, unreadable or negative unit price"),
    ("Product ID", None, "Missing order ID or product ID"),
])
def test_unusable_rows_are_removed_and_reported(raw, column, value, issue):
    raw.loc[0, column] = value
    data, report = clean(raw)
    assert len(data) == 4 and report.rows_removed == 1
    assert issues(report)[issue] == 1


def test_duplicates_are_removed(raw):
    data, report = clean(pd.concat([raw, raw.iloc[[0, 1]]]))
    assert len(data) == 5 and issues(report)["Exact duplicate rows"] == 2


def test_wrong_total_is_recalculated(raw):
    raw.loc[2, "Total Revenue"] = "9999"
    data, report = clean(raw)
    assert data.loc[data["order_id"] == "2", "total_revenue"].item() == 90
    assert issues(report)["Total revenue does not match quantity x price"] == 1


def test_missing_cost_and_stock_are_never_guessed(raw):
    data, _ = clean(raw.drop(columns=["Cost", "Stock Quantity", "Region"]))
    assert data[["cost", "profit", "stock_quantity"]].isna().all().all()
    assert (data["region"] == "Unknown").all()


def test_text_is_trimmed_and_other_headers_are_understood(raw):
    raw.loc[0, "Region"] = "  North  "
    data, _ = clean(raw.rename(columns={"Order ID": "InvoiceNo", "Quantity": "Qty", "Unit Price": "unit_price"}))
    assert sorted(data["region"].unique()) == ["North", "South"]


def test_missing_required_column_is_explained(raw):
    with pytest.raises(DataValidationError, match="Quantity"):
        clean(raw.drop(columns="Quantity"))


def test_two_columns_with_the_same_meaning_are_refused(raw):
    with pytest.raises(DataValidationError, match="Quantity"):
        clean(raw.assign(Qty="1"))


def test_no_valid_rows_is_an_error(raw):
    with pytest.raises(DataValidationError, match="No valid rows"):
        clean(raw.assign(Quantity="x"))


@pytest.mark.parametrize("content", [b"", b"Order ID,Quantity\n"])
def test_empty_files_are_refused(content):
    with pytest.raises(DataValidationError):
        read_csv(io.BytesIO(content))


@pytest.mark.parametrize("separator, encoding", [(",", "utf-8"), (";", "utf-8-sig"), ("\t", "cp1252")])
def test_separators_and_encodings(raw, separator, encoding):
    raw.loc[0, "Supplier"] = "Möbel"
    frame = read_csv(io.BytesIO(raw.to_csv(index=False, sep=separator).encode(encoding)))
    assert list(frame.columns) == list(raw.columns) and frame.loc[0, "Supplier"] == "Möbel"


def test_sqlite_import(raw, tmp_path):
    path = tmp_path / "shop.db"
    connection = sqlite3.connect(path)
    raw.to_sql("my sales", connection, index=False)
    connection.close()
    assert list_sqlite_tables(path) == ["my sales"]
    assert len(clean(read_sqlite_table(path, "my sales"))[0]) == 5
    with pytest.raises(DataValidationError):
        read_sqlite_table(path, 'my sales"; DROP TABLE x; --')


def test_file_that_is_not_a_database(tmp_path):
    path = tmp_path / "fake.db"
    path.write_bytes(b"this is not a database" * 100)
    with pytest.raises(DataValidationError):
        list_sqlite_tables(path)


def test_outliers():
    assert count_outliers(pd.Series([10, 11, 12, 13, 1000])) == 1


def test_messy_example_file():
    """Every error put into the example file is found."""
    data, report = clean(read_csv(SAMPLE_DIR / "messy_transactions.csv"))
    found = issues(report)
    assert found["Exact duplicate rows"] == 3
    assert found["Missing or unreadable order date"] == 1
    assert found["Order date in the future"] == 1
    assert found["Missing, unreadable or non-positive quantity"] == 2
    assert found["Missing order ID or product ID"] == 1
    assert found["Total revenue does not match quantity x price"] == 1
    assert found["Missing product category"] == 1
    assert found["Missing region"] == 1
    assert (report.rows_before, report.rows_after) == (123, 115)


def test_day_first_dates_are_read_the_same_way_in_the_whole_file(raw):
    raw["Order Date"] = ["13/02/2024", "13/02/2024", "03/02/2024", "2024-02-05", "04.02.2024"]
    data, report = clean(raw)
    assert sorted(set(data["order_date"].dt.strftime("%Y-%m-%d"))) == [
        "2024-02-03", "2024-02-04", "2024-02-05", "2024-02-13"]
    assert issues(report)["Dates not written as YYYY-MM-DD"] == 4


def test_mixed_day_and_month_order_is_refused(raw):
    raw.loc[0, "Order Date"], raw.loc[1, "Order Date"] = "13/02/2024", "02/13/2024"
    with pytest.raises(DataValidationError, match="YYYY-MM-DD"):
        clean(raw)


def test_dates_with_a_time_zone_are_accepted(raw):
    raw["Order Date"] = "2024-02-05T10:00:00Z"
    assert set(clean(raw)[0]["order_date"]) == {pd.Timestamp("2024-02-05")}
