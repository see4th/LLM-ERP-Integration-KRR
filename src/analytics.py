"""Sales calculations by time, product, category and region.

Every page, chart, report and assistant answer uses these functions, so the same
question always gives the same number.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from config.settings import EXCLUDED_ORDER_STATUSES

METRICS = {"revenue": "Revenue", "profit": "Profit", "units": "Units sold", "orders": "Orders",
           "margin": "Profit margin"}


@dataclass(frozen=True)
class SalesFilter:
    """Optional limits on the sales to analyse. Both dates are included."""

    start: pd.Timestamp | None = None
    end: pd.Timestamp | None = None
    regions: tuple[str, ...] = ()
    categories: tuple[str, ...] = ()


def apply_filter(sales: pd.DataFrame, limits: SalesFilter) -> pd.DataFrame:
    """Return the order lines that match every limit."""
    keep = pd.Series(True, index=sales.index)
    if limits.start is not None:
        keep &= sales["order_date"] >= limits.start
    if limits.end is not None:
        keep &= sales["order_date"] <= limits.end
    if limits.regions:
        keep &= sales["region"].isin(limits.regions)
    if limits.categories:
        keep &= sales["product_category"].isin(limits.categories)
    return sales[keep]


def counted_sales(sales: pd.DataFrame) -> pd.DataFrame:
    """Leave out cancelled, rejected and returned orders, which are not revenue."""
    excluded = {status.lower() for status in EXCLUDED_ORDER_STATUSES}
    return sales[~sales["order_status"].str.lower().isin(excluded)]


def margin_percent(profit: pd.Series | float, revenue: pd.Series | float):
    """Return profit as a percentage of revenue, empty when revenue is zero."""
    if isinstance(revenue, pd.Series):
        return (profit / revenue.where(revenue != 0) * 100).astype("float64")
    return profit / revenue * 100 if revenue else None


def summarise(sales: pd.DataFrame, by: str | list[str]) -> pd.DataFrame:
    """Total revenue, profit, units, orders and margin for each group.

    Profit and margin use only the lines whose cost is known. When no cost is known
    in a group, both stay empty instead of showing a false zero.
    """
    data = counted_sales(sales)
    data = data.assign(revenue_with_cost=data["total_revenue"].where(data["profit"].notna()))
    result = data.groupby(by, as_index=False, observed=True).agg(
        revenue=("total_revenue", "sum"),
        profit=("profit", lambda values: values.sum(min_count=1)),
        units=("quantity", "sum"),
        orders=("order_id", "nunique"),
        revenue_with_cost=("revenue_with_cost", "sum"),
    )
    result["margin"] = margin_percent(result["profit"], result["revenue_with_cost"])
    return result.drop(columns="revenue_with_cost")


def by_product(sales: pd.DataFrame) -> pd.DataFrame:
    """Results per product, highest revenue first."""
    result = summarise(sales, ["product_id", "product_name", "product_category"])
    return result.sort_values(["revenue", "product_id"], ascending=[False, True], ignore_index=True)


def by_category(sales: pd.DataFrame) -> pd.DataFrame:
    """Results per product category, highest revenue first."""
    return summarise(sales, "product_category").sort_values("revenue", ascending=False, ignore_index=True)


def by_region(sales: pd.DataFrame) -> pd.DataFrame:
    """Results per region, highest revenue first."""
    return summarise(sales, "region").sort_values("revenue", ascending=False, ignore_index=True)


def by_status(sales: pd.DataFrame) -> pd.DataFrame:
    """Number of orders and their value per order status, including cancelled ones."""
    result = sales.groupby("order_status", as_index=False).agg(
        orders=("order_id", "nunique"), revenue=("total_revenue", "sum"))
    return result.sort_values("orders", ascending=False, ignore_index=True)


def by_month(sales: pd.DataFrame) -> pd.DataFrame:
    """Results per calendar month with growth against the month before.

    Months without sales are shown as zero, so growth always compares neighbouring months.
    """
    data = counted_sales(sales)
    if data.empty:
        return pd.DataFrame({"month": pd.Series(dtype="datetime64[ns]"), **{
            name: pd.Series(dtype="float64") for name in ("revenue", "profit", "units", "orders", "margin", "growth")}})
    data = data.assign(month=data["order_date"].dt.to_period("M").dt.to_timestamp())
    result = summarise(data, "month").set_index("month")
    months = pd.date_range(result.index.min(), result.index.max(), freq="MS", name="month")
    result = result.reindex(months)
    result[["revenue", "units", "orders"]] = result[["revenue", "units", "orders"]].fillna(0)
    previous = result["revenue"].shift(1)
    result["growth"] = (result["revenue"] - previous) / previous.where(previous > 0) * 100
    return result.reset_index()


def by_year(sales: pd.DataFrame) -> pd.DataFrame:
    """Results per calendar year. The first and last years can be incomplete."""
    return summarise(sales.assign(year=sales["order_date"].dt.year), "year").sort_values("year", ignore_index=True)


def rank_products(sales: pd.DataFrame, metric: str = "revenue", count: int = 5, best: bool = True) -> pd.DataFrame:
    """Return the best or worst products by one of the METRICS."""
    if metric not in METRICS:
        raise ValueError(f"The metric must be one of {', '.join(METRICS)}.")
    products = by_product(sales).dropna(subset=[metric])
    products = products.sort_values([metric, "product_id"], ascending=[not best, True])
    return products.head(count).reset_index(drop=True)


def recent_orders(sales: pd.DataFrame, count: int = 10) -> pd.DataFrame:
    """Return the latest orders with their totals."""
    orders = sales.groupby("order_id", as_index=False).agg(
        order_date=("order_date", "first"), customer_id=("customer_id", "first"), region=("region", "first"),
        order_status=("order_status", "first"), units=("quantity", "sum"), revenue=("total_revenue", "sum"))
    return orders.sort_values(["order_date", "order_id"], ascending=False).head(count).reset_index(drop=True)
