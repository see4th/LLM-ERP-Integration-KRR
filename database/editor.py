"""Add, change and delete single customers, products and orders.

Only the Add and Edit page uses this module. The AI assistant has no access to it.
Every change is one transaction and is written to the history.
"""

from __future__ import annotations

import math
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy import Connection, Engine, delete, func, insert, select, update

from config.settings import EXCLUDED_ORDER_STATUSES
from database.models import Customer, ImportLog, Order, OrderItem, Product, Purchase
from src.schema import UNKNOWN

ORDER_STATUSES = ["Shipped", "In process", "Cancelled", "Returned"]


class EditError(ValueError):
    """Raised when a change is not possible, with a message suitable for the user."""


@dataclass(frozen=True)
class OrderLine:
    product_id: str
    quantity: float
    unit_price: float
    discount: float = 0.0


def counts_as_sale(status: str) -> bool:
    return status.lower() not in {name.lower() for name in EXCLUDED_ORDER_STATUSES}


@contextmanager
def _change(engine: Engine) -> Iterator[tuple[Connection, list[str]]]:
    """Run one change. Any error undoes all of it. The text added to the list goes into the history."""
    with engine.begin() as connection:
        history: list[str] = []
        yield connection, history
        connection.execute(insert(ImportLog), [{
            "imported_at": datetime.now().replace(microsecond=0), "source_name": " ".join(history)[:255],
            "mode": "edit", "rows_imported": 1, "rows_removed": 0}])


def _next_id(connection: Connection, *columns) -> str:
    """Return the highest number in use plus one."""
    used = [int(value) for column in columns for value in connection.scalars(select(column).distinct())
            if value.isascii() and value.isdigit()]
    return str(max(used, default=0) + 1)


def _text(value: str | None, name: str, longest: int) -> str:
    text = " ".join((value or "").split())
    if not text:
        raise EditError(f"Please fill in the {name}.")
    if len(text) > longest:
        raise EditError(f"The {name} can have at most {longest} characters.")
    return text


def _amount(value: float | None, name: str) -> float | None:
    """Check an optional number. Empty means unknown, which is different from zero."""
    if value is None:
        return None
    if not math.isfinite(value) or value < 0:
        raise EditError(f"The {name} cannot be negative.")
    return float(value)


def _row(connection: Connection, model: type, key, value: str):
    row = connection.execute(select(model.__table__).where(key == value)).mappings().first()
    if row is None:
        raise EditError("This record no longer exists. It may have been deleted in another window.")
    return row


def _move_stock(connection: Connection, product_id: str, units: float) -> None:
    """Add units to the stock, or take them out when negative. Unknown stock stays unknown."""
    product = _row(connection, Product, Product.product_id, product_id)
    if product["stock_quantity"] is None:
        return
    left = product["stock_quantity"] + units
    if left < 0:
        raise EditError(f"There are only {product['stock_quantity']:,.0f} units of {product['product_name']} in stock. "
                        "Lower the quantity, correct the stock, or do not change the stock with this order.")
    connection.execute(update(Product).where(Product.product_id == product_id).values(stock_quantity=left))


def _move_order_stock(connection: Connection, order_id: str, direction: int) -> None:
    lines = connection.execute(select(OrderItem.product_id, OrderItem.quantity)
                               .where(OrderItem.order_id == order_id)).all()
    for product_id, quantity in lines:
        _move_stock(connection, product_id, direction * quantity)


def save_customer(engine: Engine, name: str, region: str, customer_id: str | None = None) -> str:
    """Add a customer, or change the one with this ID. Returns the ID."""
    values = {"customer_name": _text(name, "customer name", 255), "region": _text(region, "region", 120)}
    with _change(engine) as (connection, history):
        if customer_id is None:
            customer_id = _next_id(connection, Customer.customer_id)
            connection.execute(insert(Customer).values(customer_id=customer_id, **values))
            history.append(f"Added customer {values['customer_name']} ({customer_id})")
        else:
            _row(connection, Customer, Customer.customer_id, customer_id)
            connection.execute(update(Customer).where(Customer.customer_id == customer_id).values(**values))
            history.append(f"Changed customer {values['customer_name']} ({customer_id})")
    return customer_id


def delete_customer(engine: Engine, customer_id: str) -> None:
    with _change(engine) as (connection, history):
        row = _row(connection, Customer, Customer.customer_id, customer_id)
        orders = connection.scalar(select(func.count()).where(Order.customer_id == customer_id))
        if orders:
            raise EditError(f"This customer has {orders:,} orders, so the customer must stay. Otherwise the sales "
                            "history would be wrong.")
        connection.execute(delete(Customer).where(Customer.customer_id == customer_id))
        history.append(f"Deleted customer {row['customer_name'] or ''} ({customer_id})")


def save_product(engine: Engine, name: str, category: str, supplier: str | None = None,
                 sale_price: float | None = None, unit_cost: float | None = None,
                 stock_quantity: float | None = None, reorder_point: float | None = None,
                 product_id: str | None = None) -> str:
    """Add a product, or change the one with this ID. Returns the ID."""
    values = {
        "product_name": _text(name, "product name", 255), "product_category": _text(category, "category", 120),
        "supplier": _text(supplier or UNKNOWN, "supplier", 255), "sale_price": _amount(sale_price, "selling price"),
        "unit_cost": _amount(unit_cost, "cost"), "stock_quantity": _amount(stock_quantity, "stock"),
        "reorder_point": _amount(reorder_point, "low-stock limit"),
    }
    with _change(engine) as (connection, history):
        if product_id is None:
            same = connection.scalar(select(Product.product_id).where(
                func.lower(Product.product_name) == values["product_name"].lower()).limit(1))
            if same is not None:
                raise EditError(f"There is already a product called {values['product_name']}. Change that one instead.")
            # Purchased parts have IDs too, and a new product must not look like one of them.
            product_id = _next_id(connection, Product.product_id, Purchase.product_id)
            connection.execute(insert(Product).values(product_id=product_id, **values))
            history.append(f"Added product {values['product_name']} ({product_id})")
        else:
            before = _row(connection, Product, Product.product_id, product_id)
            connection.execute(update(Product).where(Product.product_id == product_id).values(**values))
            history.append(f"Changed product {values['product_name']} ({product_id})")
            if before["stock_quantity"] != values["stock_quantity"]:
                old, new = (("unknown" if value is None else f"{value:,.0f}")
                            for value in (before["stock_quantity"], values["stock_quantity"]))
                history.append(f"stock from {old} to {new}")
    return product_id


def delete_product(engine: Engine, product_id: str) -> None:
    with _change(engine) as (connection, history):
        row = _row(connection, Product, Product.product_id, product_id)
        if connection.scalar(select(OrderItem.order_id).where(OrderItem.product_id == product_id).limit(1)):
            raise EditError("This product has been sold, so it must stay. Otherwise the sales history would be wrong.")
        connection.execute(delete(Product).where(Product.product_id == product_id))
        history.append(f"Deleted product {row['product_name']} ({product_id})")


def _check_order(day: date, status: str) -> None:
    if day > date.today():
        raise EditError("The order date cannot be in the future.")
    if status not in ORDER_STATUSES:
        raise EditError(f"The status must be one of {', '.join(ORDER_STATUSES)}.")


def add_order(engine: Engine, customer_id: str, day: date, status: str, lines: list[OrderLine],
              change_stock: bool = True) -> str:
    """Add an order and return its ID. Revenue, cost and profit are calculated here."""
    _check_order(day, status)
    if not lines:
        raise EditError("Choose at least one product.")
    with _change(engine) as (connection, history):
        customer = _row(connection, Customer, Customer.customer_id, customer_id)
        order_id = _next_id(connection, Order.order_id)
        connection.execute(insert(Order).values(order_id=order_id, order_date=day, customer_id=customer_id,
                                                region=customer["region"], order_status=status))
        for number, line in enumerate(lines, start=1):
            product = _row(connection, Product, Product.product_id, line.product_id)
            if not math.isfinite(line.quantity) or line.quantity <= 0:
                raise EditError(f"The quantity of {product['product_name']} must be more than 0.")
            _amount(line.unit_price, "price")
            if not 0 <= line.discount <= 1:
                raise EditError("The discount must be between 0% and 100%.")
            revenue = round(line.quantity * line.unit_price * (1 - line.discount), 2)
            cost = None if product["unit_cost"] is None else round(product["unit_cost"] * line.quantity, 2)
            connection.execute(insert(OrderItem).values(
                order_id=order_id, line_number=number, product_id=line.product_id, quantity=line.quantity,
                unit_price=line.unit_price, discount=line.discount, total_revenue=revenue, cost=cost,
                profit=None if cost is None else round(revenue - cost, 2)))
        if change_stock and counts_as_sale(status):
            _move_order_stock(connection, order_id, -1)
        history.append(f"Added order {order_id}")
    return order_id


def update_order(engine: Engine, order_id: str, day: date, status: str, change_stock: bool = True) -> None:
    """Change the date or status. A cancelled order can give its units back to the stock."""
    with _change(engine) as (connection, history):
        before = _row(connection, Order, Order.order_id, order_id)
        # An imported order may have another status, which is fine as long as it stays the same.
        _check_order(day, ORDER_STATUSES[0] if status == before["order_status"] else status)
        connection.execute(update(Order).where(Order.order_id == order_id).values(order_date=day, order_status=status))
        was, now = counts_as_sale(before["order_status"]), counts_as_sale(status)
        if change_stock and was != now:
            _move_order_stock(connection, order_id, 1 if was else -1)
        history.append(f"Changed order {order_id}: {status}, {day}")


def delete_order(engine: Engine, order_id: str, change_stock: bool = True) -> None:
    """Delete an order that was entered by mistake."""
    with _change(engine) as (connection, history):
        row = _row(connection, Order, Order.order_id, order_id)
        if connection.scalar(select(func.count()).select_from(Order)) == 1:
            raise EditError("This is the only order. The pages need at least one, so add another order first.")
        if change_stock and counts_as_sale(row["order_status"]):
            _move_order_stock(connection, order_id, 1)
        connection.execute(delete(OrderItem).where(OrderItem.order_id == order_id))
        connection.execute(delete(Order).where(Order.order_id == order_id))
        history.append(f"Deleted order {order_id}")
