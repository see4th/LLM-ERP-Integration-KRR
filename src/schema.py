"""The single definition of the ERP transaction columns used by every module."""

from __future__ import annotations

import re

# Canonical column name -> title shown to people and used in exported files.
COLUMN_TITLES: dict[str, str] = {
    "order_id": "Order ID",
    "order_date": "Order Date",
    "customer_id": "Customer ID",
    "product_id": "Product ID",
    "product_name": "Product Name",
    "product_category": "Product Category",
    "quantity": "Quantity",
    "unit_price": "Unit Price",
    "discount": "Discount",
    "total_revenue": "Total Revenue",
    "cost": "Cost",
    "profit": "Profit",
    "stock_quantity": "Stock Quantity",
    "reorder_point": "Reorder Point",
    "supplier": "Supplier",
    "region": "Region",
    "order_status": "Order Status",
}
COLUMNS = list(COLUMN_TITLES)

# A file without these columns cannot be analysed at all.
REQUIRED_COLUMNS = ["order_id", "order_date", "product_id", "quantity", "unit_price"]

NUMERIC_COLUMNS = [
    "quantity", "unit_price", "discount", "total_revenue", "cost", "profit",
    "stock_quantity", "reorder_point",
]
TEXT_COLUMNS = [
    "order_id", "customer_id", "product_id", "product_name", "product_category",
    "supplier", "region", "order_status",
]

# Label used when a text value is missing. Missing numbers stay empty (NaN).
UNKNOWN = "Unknown"

# Regions that can be chosen for a customer even before there are any sales in them.
ARAB_COUNTRIES = [
    "Algeria", "Bahrain", "Comoros", "Djibouti", "Egypt", "Iraq", "Jordan", "Kuwait", "Lebanon", "Libya",
    "Mauritania", "Morocco", "Oman", "Palestine", "Qatar", "Saudi Arabia", "Somalia", "Sudan", "Syria", "Tunisia",
    "United Arab Emirates", "Yemen",
]

# Other common header spellings accepted on import.
ALIASES = {
    "order_no": "order_id", "order_number": "order_id", "invoice": "order_id",
    "invoice_no": "order_id", "date": "order_date", "invoice_date": "order_date",
    "customer": "customer_id", "product": "product_name", "stock_code": "product_id",
    "sku": "product_id", "description": "product_name", "category": "product_category",
    "qty": "quantity", "price": "unit_price", "revenue": "total_revenue",
    "sales": "total_revenue", "total": "total_revenue", "total_cost": "cost",
    "stock": "stock_quantity", "vendor": "supplier", "country": "region",
    "territory": "region", "status": "order_status",
}


def canonical_name(header: object) -> str:
    """Turn a file header such as 'Order ID' or 'OrderDate' into 'order_id' style."""
    text = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", str(header).strip())
    text = re.sub(r"[^A-Za-z0-9]+", "_", text).strip("_").lower()
    return ALIASES.get(text, text)
