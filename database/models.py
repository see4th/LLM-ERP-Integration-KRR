"""Database tables. They work on SQLite and PostgreSQL."""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import Date, DateTime, Float, ForeignKey, Index, Integer, String
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Base class of all tables."""


class Customer(Base):
    __tablename__ = "customers"

    customer_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    region: Mapped[str] = mapped_column(String(120))
    customer_name: Mapped[str | None] = mapped_column(String(255))


class Product(Base):
    """Stock is stored per product, so it is never counted once per sale."""

    __tablename__ = "products"

    product_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    product_name: Mapped[str] = mapped_column(String(255))
    product_category: Mapped[str] = mapped_column(String(120), index=True)
    supplier: Mapped[str] = mapped_column(String(255))
    unit_cost: Mapped[float | None] = mapped_column(Float)
    stock_quantity: Mapped[float | None] = mapped_column(Float)
    reorder_point: Mapped[float | None] = mapped_column(Float)
    sale_price: Mapped[float | None] = mapped_column(Float)


class Order(Base):
    __tablename__ = "orders"

    order_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    order_date: Mapped[date] = mapped_column(Date, index=True)
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.customer_id"))
    region: Mapped[str] = mapped_column(String(120), index=True)
    order_status: Mapped[str] = mapped_column(String(60))


class OrderItem(Base):
    __tablename__ = "order_items"

    order_id: Mapped[str] = mapped_column(ForeignKey("orders.order_id"), primary_key=True)
    line_number: Mapped[int] = mapped_column(Integer, primary_key=True)
    product_id: Mapped[str] = mapped_column(ForeignKey("products.product_id"))
    quantity: Mapped[float] = mapped_column(Float)
    unit_price: Mapped[float] = mapped_column(Float)
    discount: Mapped[float] = mapped_column(Float)
    total_revenue: Mapped[float] = mapped_column(Float)
    cost: Mapped[float | None] = mapped_column(Float)
    profit: Mapped[float | None] = mapped_column(Float)

    __table_args__ = (Index("ix_order_items_product", "product_id"),)


class Employee(Base):
    """Staff without names, birth dates or other private details."""

    __tablename__ = "employees"

    employee_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    job_title: Mapped[str] = mapped_column(String(120))
    department: Mapped[str] = mapped_column(String(120))
    hire_date: Mapped[date] = mapped_column(Date)
    hourly_rate: Mapped[float] = mapped_column(Float)
    vacation_hours: Mapped[float] = mapped_column(Float)
    sick_leave_hours: Mapped[float] = mapped_column(Float)


class Purchase(Base):
    """One row per product on a purchase order. Purchased parts are not always products that are sold."""

    __tablename__ = "purchases"

    purchase_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    line_number: Mapped[int] = mapped_column(Integer, primary_key=True)
    order_date: Mapped[date] = mapped_column(Date)
    supplier: Mapped[str] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(60))
    product_id: Mapped[str] = mapped_column(String(64), index=True)
    product_name: Mapped[str] = mapped_column(String(255))
    quantity: Mapped[float] = mapped_column(Float)
    unit_price: Mapped[float] = mapped_column(Float)
    total: Mapped[float] = mapped_column(Float)
    received: Mapped[float] = mapped_column(Float)
    returned: Mapped[float] = mapped_column(Float)


class ImportLog(Base):
    """One row per import or edit, shown as the history on the Data Management page."""

    __tablename__ = "import_log"

    import_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    imported_at: Mapped[datetime] = mapped_column(DateTime)
    source_name: Mapped[str] = mapped_column(String(255))
    mode: Mapped[str] = mapped_column(String(20))
    rows_imported: Mapped[int] = mapped_column(Integer)
    rows_removed: Mapped[int] = mapped_column(Integer)
