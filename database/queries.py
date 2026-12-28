"""Read-only queries. Every value is a bound parameter and no SQL text is accepted."""

from __future__ import annotations

from datetime import date

import pandas as pd
from sqlalchemy import Engine, func, inspect, or_, select

from database.models import Customer, Employee, ImportLog, Order, OrderItem, Product, Purchase
from src.schema import ARAB_COUNTRIES


def has_data(engine: Engine) -> bool:
    """True when the tables exist and hold at least one order line."""
    if not inspect(engine).has_table("order_items"):
        return False
    with engine.connect() as connection:
        return connection.scalar(select(OrderItem.order_id).limit(1)) is not None


def data_version(engine: Engine) -> int:
    """Return the number of the last import or edit. Pages use it to know when to reload."""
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
        Product.unit_cost, Product.stock_quantity, Product.reorder_point, Product.sale_price,
    ).order_by(Product.product_name)
    with engine.connect() as connection:
        frame = pd.read_sql(statement, connection)
    numbers = ["unit_cost", "stock_quantity", "reorder_point", "sale_price"]
    frame[numbers] = frame[numbers].astype("float64")
    return frame


def customer_label(customer_id: str, name: str | None, region: str) -> str:
    """Describe a customer. The included data has numbers instead of names."""
    return f"{name} ({customer_id}), {region}" if name else f"Customer {customer_id}, {region}"


def find_customers(engine: Engine, words: str = "", limit: int = 50) -> dict[str, dict]:
    """Return customers whose name, ID or region contains the words, by ID. Named customers come first."""
    statement = select(Customer.__table__)
    if words.strip():
        statement = statement.where(or_(*(column.icontains(words.strip(), autoescape=True) for column in
                                          (Customer.customer_name, Customer.customer_id, Customer.region))))
    statement = statement.order_by(Customer.customer_name.is_(None), Customer.customer_name, Customer.customer_id)
    with engine.connect() as connection:
        return {row["customer_id"]: dict(row) for row in connection.execute(statement.limit(limit)).mappings()}


def find_orders(engine: Engine, words: str = "", limit: int = 50) -> dict[str, dict]:
    """Return orders whose number or customer matches the words, by ID, newest first."""
    statement = select(Order.__table__, Customer.customer_name).join(
        Customer, Customer.customer_id == Order.customer_id)
    if words.strip():
        statement = statement.where(or_(
            Order.order_id == words.strip(), Order.customer_id == words.strip(),
            Customer.customer_name.icontains(words.strip(), autoescape=True)))
    with engine.connect() as connection:
        rows = connection.execute(statement.order_by(Order.order_date.desc(), Order.order_id.desc()).limit(limit))
        return {row["order_id"]: dict(row) for row in rows.mappings()}


def load_customers(engine: Engine) -> pd.DataFrame:
    """Return one row per customer, also those without orders."""
    with engine.connect() as connection:
        return pd.read_sql(select(Customer.customer_id, Customer.customer_name, Customer.region), connection)


def order_lines(engine: Engine, order_id: str) -> pd.DataFrame:
    """Return the products of one order."""
    statement = select(Product.product_name, OrderItem.quantity, OrderItem.unit_price, OrderItem.total_revenue).join(
        Product, Product.product_id == OrderItem.product_id).where(
        OrderItem.order_id == order_id).order_by(OrderItem.line_number)
    with engine.connect() as connection:
        return pd.read_sql(statement, connection)


def load_catalogue(engine: Engine) -> dict[str, dict]:
    """Return every product by ID with all its details, for editing."""
    with engine.connect() as connection:
        rows = connection.execute(select(Product.__table__).order_by(Product.product_name)).mappings()
        return {row["product_id"]: dict(row) for row in rows}


def usual_price(engine: Engine, product: dict) -> float | None:
    """Return the selling price, or the price of the last sale when none is stored."""
    if product["sale_price"] is not None:
        return product["sale_price"]
    statement = select(OrderItem.unit_price).join(Order, Order.order_id == OrderItem.order_id).where(
        OrderItem.product_id == product["product_id"]).order_by(
        Order.order_date.desc(), OrderItem.order_id.desc(), OrderItem.line_number.desc()).limit(1)
    with engine.connect() as connection:
        return connection.scalar(statement)


def regions(engine: Engine) -> list[str]:
    """Return every region that can be chosen: those in use and the Arab countries."""
    with engine.connect() as connection:
        return sorted({*connection.scalars(select(Customer.region).distinct()), *ARAB_COUNTRIES})


def last_order_date(engine: Engine) -> date | None:
    with engine.connect() as connection:
        return connection.scalar(select(func.max(Order.order_date)))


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
    """Return the most recent imports and edits, newest first."""
    statement = select(
        ImportLog.imported_at, ImportLog.source_name, ImportLog.mode,
        ImportLog.rows_imported, ImportLog.rows_removed,
    ).order_by(ImportLog.import_id.desc()).limit(limit)
    with engine.connect() as connection:
        return pd.read_sql(statement, connection)
