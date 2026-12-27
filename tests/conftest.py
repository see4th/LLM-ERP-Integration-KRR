"""Shared test data: a small shop whose results were worked out by hand."""

import pandas as pd
import pytest

from src.preprocessing import clean
from src.query_engine import BusinessData

HEADERS = ["Order ID", "Order Date", "Customer ID", "Product ID", "Product Name", "Product Category", "Quantity",
           "Unit Price", "Discount", "Total Revenue", "Cost", "Stock Quantity", "Reorder Point", "Supplier",
           "Region", "Order Status"]
ROWS = [
    # January 2025: 200 + 50 = 250 revenue, 120 + 20 = 140 cost
    ["1", "2025-01-10", "C1", "P1", "Desk", "Furniture", 2, 100, 0, 200, 120, 5, 10, "Oak Ltd", "North", "Shipped"],
    ["1", "2025-01-10", "C1", "P2", "Lamp", "Lighting", 1, 50, 0, 50, 20, 40, 10, "Glow Inc", "North", "Shipped"],
    # February 2025: 90 + 300 = 390 revenue, 60 + 330 = 390 cost
    ["2", "2025-02-05", "C2", "P1", "Desk", "Furniture", 1, 100, 0.1, 90, 60, 5, 10, "Oak Ltd", "South", "Shipped"],
    ["3", "2025-02-20", "C1", "P3", "Sofa", "Furniture", 1, 300, 0, 300, 330, 0, 2, "Oak Ltd", "North", "Shipped"],
    # Cancelled: never counted as revenue
    ["4", "2025-02-21", "C3", "P2", "Lamp", "Lighting", 10, 50, 0, 500, 200, 40, 10, "Glow Inc", "South", "Cancelled"],
]


@pytest.fixture
def raw() -> pd.DataFrame:
    return pd.DataFrame(ROWS, columns=HEADERS).astype(str)


@pytest.fixture
def cleaned(raw) -> pd.DataFrame:
    return clean(raw)[0]


@pytest.fixture
def database_url(tmp_path) -> str:
    return f"sqlite:///{(tmp_path / 'test folder' / 'erp.db').as_posix()}"


@pytest.fixture
def data(cleaned, database_url) -> BusinessData:
    """The shop after a full round trip through the database."""
    from database.connection import create_read_engine, create_write_engine
    from database.importer import import_transactions
    from database.queries import load_products, load_sales

    writer = create_write_engine(database_url)
    import_transactions(writer, cleaned, "test.csv")
    reader = create_read_engine(database_url)
    yield BusinessData(load_sales(reader), load_products(reader))
    writer.dispose()
    reader.dispose()
