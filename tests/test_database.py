import pandas as pd
import pytest
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from database.connection import create_read_engine, create_write_engine
from database.importer import import_transactions
from database.queries import data_version, has_data, import_history, load_products, load_sales
from src.preprocessing import clean


@pytest.fixture
def engines(database_url):
    writer, reader = create_write_engine(database_url), create_read_engine(database_url)
    yield writer, reader
    writer.dispose()
    reader.dispose()


def test_round_trip(engines, cleaned):
    writer, reader = engines
    assert not has_data(reader)
    assert import_transactions(writer, cleaned, "a.csv") == 5
    sales = load_sales(reader)
    assert has_data(reader) and len(sales) == 5
    assert sales["total_revenue"].sum() == cleaned["total_revenue"].sum()
    assert load_products(reader).set_index("product_id")["stock_quantity"].to_dict() == {"P1": 5, "P2": 40, "P3": 0}


@pytest.mark.parametrize("mode", ["add", "replace"])
def test_importing_twice_makes_no_duplicates(engines, cleaned, mode):
    writer, reader = engines
    import_transactions(writer, cleaned, "a.csv", mode)
    import_transactions(writer, cleaned, "a.csv", mode)
    assert len(load_sales(reader)) == 5
    assert data_version(reader) == 2 and len(import_history(reader)) == 2


def test_add_updates_existing_orders_and_keeps_the_others(engines, cleaned):
    writer, reader = engines
    import_transactions(writer, cleaned, "a.csv")
    change = cleaned[cleaned["order_id"] == "2"].assign(quantity=3.0, total_revenue=270.0, stock_quantity=1.0)
    new = change.assign(order_id="9", customer_id="C9", product_id="P9", product_name="Chair")
    import_transactions(writer, pd.concat([change, new]), "b.csv", "add")
    sales = load_sales(reader)
    assert len(sales) == 6
    assert sales.loc[sales["order_id"] == "2", "total_revenue"].item() == 270
    assert load_products(reader).set_index("product_id").loc["P1", "stock_quantity"] == 1


def test_replace_removes_old_data(engines, cleaned):
    writer, reader = engines
    import_transactions(writer, cleaned, "a.csv")
    import_transactions(writer, cleaned.head(2), "b.csv", "replace")
    assert len(load_sales(reader)) == 2 and len(load_products(reader)) == 2


def test_failed_import_changes_nothing(engines, cleaned):
    writer, reader = engines
    import_transactions(writer, cleaned, "a.csv")
    broken = cleaned.astype({"quantity": object})
    broken.loc[3, "quantity"] = None  # the database refuses an empty quantity
    broken["cost"] = 1.0
    with pytest.raises(Exception):
        import_transactions(writer, broken, "b.csv", "replace")
    assert len(load_sales(reader)) == 5 and data_version(reader) == 1


@pytest.mark.parametrize("statement", [
    "DELETE FROM orders", "UPDATE products SET stock_quantity = 0", "DROP TABLE order_items",
    "INSERT INTO customers VALUES ('X', 'Y')",
])
def test_analysis_connection_cannot_change_data(engines, cleaned, statement):
    writer, reader = engines
    import_transactions(writer, cleaned, "a.csv")
    with pytest.raises(OperationalError), reader.begin() as connection:
        connection.execute(text(statement))
    assert len(load_sales(reader)) == 5


def test_wrong_input_is_refused(engines, cleaned):
    writer, _ = engines
    with pytest.raises(ValueError):
        import_transactions(writer, cleaned, "a.csv", "delete")
    with pytest.raises(ValueError):
        import_transactions(writer, cleaned.head(0), "a.csv")
    with pytest.raises(ValueError):
        create_read_engine("mysql://localhost/x")


def test_add_never_erases_known_product_details(engines, cleaned):
    writer, reader = engines
    import_transactions(writer, cleaned, "a.csv")
    before = load_products(reader).set_index("product_id").loc["P1"]
    bare = clean(pd.DataFrame({"Order ID": ["10"], "Order Date": ["2025-03-01"], "Product ID": ["P1"],
                               "Quantity": ["1"], "Unit Price": ["100"]}))[0]
    import_transactions(writer, bare, "without_stock.csv", "add")
    assert load_products(reader).set_index("product_id").loc["P1"].equals(before)


def test_add_older_sales_keeps_the_newer_stock(engines, cleaned):
    writer, reader = engines
    import_transactions(writer, cleaned, "a.csv")
    old = cleaned[cleaned["order_id"] == "2"].assign(
        order_id="11", order_date=pd.Timestamp("2024-01-01"), stock_quantity=999.0)
    import_transactions(writer, old, "old.csv", "add")
    assert load_products(reader).set_index("product_id").loc["P1", "stock_quantity"] == 5
