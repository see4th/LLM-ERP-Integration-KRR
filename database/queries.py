"""Read-only queries. Every value is a bound parameter and no SQL text is accepted."""

from __future__ import annotations

import pandas as pd
from sqlalchemy import Engine, func, inspect, select

from database.models import Employee, ImportLog, Order, OrderItem, Product, Purchase


def has_data(engine: Engine) -> bool:
    """True when the tables exist and hold at least one order line."""
    if not inspect(engine).has_table("order_items"):
        return False
    with engine.connect() as connection:
        return connection.scalar(select(OrderItem.order_id).limit(1)) is not None


def data_version(engine: Engine) -> int:
    """Return the number of the last import. Pages use it to know when to reload."""
    if not inspect(engine).has_table("import_log"):
        return 0
    with engine.connect() as connection:
        return connection.scalar(select(func.max(ImportLog.import_id))) or 0


def load_sales(engine: Engine) -> pd.DataFrame:
    """Return one row per order line with its order and product details."""
    statement = (
        select(
            OrderItem.order_id, OrderItem.line_number, Order.order_date, Order.customer_id,
            OrderItem.product_id, Product.product_name, Product.product_category,
            OrderItem.quantity, OrderItem.unit_price, OrderItem.discount, OrderItem.total_revenue,
            OrderItem.cost, OrderItem.profit, Product.supplier, Order.region, Order.order_status,
        )
        .join(Order, Order.order_id == OrderItem.order_id)
        .join(Product, Product.product_id == OrderItem.product_id)
        .order_by(Order.order_date, OrderItem.order_id, OrderItem.line_number)
    )
    with engine.connect() as connection:
        frame = pd.read_sql(statement, connection)
    frame["order_date"] = pd.to_datetime(frame["order_date"])
    for column in ("cost", "profit"):
        frame[column] = frame[column].astype("float64")
    return frame


def load_products(engine: Engine) -> pd.DataFrame:
    """Return one row per product with its stock."""
    statement = select(
        Product.product_id, Product.product_name, Product.product_category, Product.supplier,
        Product.unit_cost, Product.stock_quantity, Product.reorder_point,
    ).order_by(Product.product_name)
    with engine.connect() as connection:
        frame = pd.read_sql(statement, connection)
    numbers = ["unit_cost", "stock_quantity", "reorder_point"]
    frame[numbers] = frame[numbers].astype("float64")
    return frame


def _load_table(engine: Engine, model: type, day: str) -> pd.DataFrame:
    """Return a whole table. A database made by an older version gives an empty one."""
    columns = list(model.__table__.columns.keys())
    if inspect(engine).has_table(model.__tablename__):
        with engine.connect() as connection:
            frame = pd.read_sql(select(model.__table__), connection)
    else:
        frame = pd.DataFrame(columns=columns)
    frame[day] = pd.to_datetime(frame[day])
    return frame


def load_employees(engine: Engine) -> pd.DataFrame:
    """Return one row per employee."""
    return _load_table(engine, Employee, "hire_date")


def load_purchases(engine: Engine) -> pd.DataFrame:
    """Return one row per purchase order line."""
    return _load_table(engine, Purchase, "order_date")


def import_history(engine: Engine, limit: int = 20) -> pd.DataFrame:
    """Return the most recent imports, newest first."""
    statement = select(
        ImportLog.imported_at, ImportLog.source_name, ImportLog.mode,
        ImportLog.rows_imported, ImportLog.rows_removed,
    ).order_by(ImportLog.import_id.desc()).limit(limit)
    with engine.connect() as connection:
        return pd.read_sql(statement, connection)
