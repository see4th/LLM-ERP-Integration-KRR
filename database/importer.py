"""Write cleaned transactions to the database. This is the only module that changes data."""

from __future__ import annotations

from datetime import datetime

import pandas as pd
from sqlalchemy import Connection, Engine, bindparam, delete, insert, select, update

from database.models import Customer, ImportLog, Order, OrderItem, Product

IMPORT_MODES = ("replace", "add")
ID_BATCH = 500


def _records(frame: pd.DataFrame) -> list[dict]:
    """Convert to plain Python values, with None for missing ones."""
    return frame.astype(object).where(frame.notna(), None).to_dict("records")


def _split_tables(data: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Split the flat transactions into the four related tables."""
    data = data.sort_values("order_date", kind="stable")
    orders = data.drop_duplicates("order_id", keep="first")[
        ["order_id", "order_date", "customer_id", "region", "order_status"]].copy()
    orders["order_date"] = orders["order_date"].dt.date

    # The most recent sale holds the current product details.
    products = data.assign(unit_cost=data["cost"] / data["quantity"]).drop_duplicates("product_id", keep="last")
    items = data.assign(line_number=data.groupby("order_id").cumcount() + 1)
    return {
        "customers": data.drop_duplicates("customer_id", keep="last")[["customer_id", "region"]],
        "products": products[["product_id", "product_name", "product_category", "supplier",
                              "unit_cost", "stock_quantity", "reorder_point"]],
        "orders": orders,
        "items": items[["order_id", "line_number", "product_id", "quantity", "unit_price", "discount",
                        "total_revenue", "cost", "profit"]],
    }


def _upsert(connection: Connection, model: type, frame: pd.DataFrame, key: str) -> None:
    """Update the rows that already exist and insert the others."""
    column = getattr(model, key)
    existing = set(connection.scalars(select(column)))
    is_known = frame[key].isin(existing)
    known, new = _records(frame[is_known]), _records(frame[~is_known])
    if known:
        values = {name: bindparam(name) for name in frame.columns if name != key}
        statement = update(model.__table__).where(column == bindparam("row_key")).values(**values)
        connection.execute(statement, [{**{k: v for k, v in row.items() if k != key}, "row_key": row[key]}
                                       for row in known])
    if new:
        connection.execute(insert(model), new)


def import_transactions(engine: Engine, data: pd.DataFrame, source_name: str,
                        mode: str = "replace", rows_removed: int = 0) -> int:
    """Import cleaned data in one transaction and return the number of order lines written.

    replace: delete all current data first.
    add:     keep current data. An order that is already stored is replaced by the new
             version, so importing the same file twice never creates duplicates.
    """
    if mode not in IMPORT_MODES:
        raise ValueError(f"The import mode must be one of {', '.join(IMPORT_MODES)}.")
    if data.empty:
        raise ValueError("There are no rows to import.")
    tables = _split_tables(data)
    with engine.begin() as connection:  # any error rolls everything back
        if mode == "replace":
            for model in (OrderItem, Order, Product, Customer):
                connection.execute(delete(model))
        else:
            order_ids = tables["orders"]["order_id"].tolist()
            for start in range(0, len(order_ids), ID_BATCH):
                batch = order_ids[start:start + ID_BATCH]
                connection.execute(delete(OrderItem).where(OrderItem.order_id.in_(batch)))
        _upsert(connection, Customer, tables["customers"], "customer_id")
        _upsert(connection, Product, tables["products"], "product_id")
        _upsert(connection, Order, tables["orders"], "order_id")
        connection.execute(insert(OrderItem), _records(tables["items"]))
        connection.execute(insert(ImportLog), [{
            "imported_at": datetime.now().replace(microsecond=0), "source_name": source_name[:255],
            "mode": mode, "rows_imported": len(data), "rows_removed": int(rows_removed),
        }])
    return len(data)
