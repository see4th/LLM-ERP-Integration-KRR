"""Business KPIs and inventory rules."""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from src.analytics import by_month, counted_sales, margin_percent

OUT_OF_STOCK, LOW, HEALTHY, NO_RECORD = "Out of stock", "Low stock", "In stock", "No stock record"
STOCK_STATUSES = [OUT_OF_STOCK, LOW, HEALTHY, NO_RECORD]


@dataclass(frozen=True)
class SalesKpis:
    """Headline figures. None means the data cannot answer, not zero."""

    total_revenue: float
    total_orders: int
    units_sold: float
    average_order_value: float | None
    total_profit: float | None
    profit_margin: float | None
    cost_coverage: float | None
    latest_month: pd.Timestamp | None
    latest_month_revenue: float | None
    monthly_growth: float | None


def sales_kpis(sales: pd.DataFrame) -> SalesKpis:
    """Calculate the sales KPIs. Cancelled, rejected and returned orders are not counted."""
    data = counted_sales(sales)
    revenue, orders = float(data["total_revenue"].sum()), int(data["order_id"].nunique())
    with_cost = data[data["profit"].notna()]
    revenue_with_cost = float(with_cost["total_revenue"].sum())
    profit = float(with_cost["profit"].sum()) if len(with_cost) else None
    months = by_month(sales)
    latest = months.iloc[-1] if len(months) else None
    growth = float(latest["growth"]) if latest is not None and pd.notna(latest["growth"]) else None
    return SalesKpis(
        total_revenue=revenue,
        total_orders=orders,
        units_sold=float(data["quantity"].sum()),
        average_order_value=revenue / orders if orders else None,
        total_profit=profit,
        profit_margin=margin_percent(profit, revenue_with_cost) if profit is not None else None,
        cost_coverage=revenue_with_cost / revenue * 100 if revenue else None,
        latest_month=latest["month"] if latest is not None else None,
        latest_month_revenue=float(latest["revenue"]) if latest is not None else None,
        monthly_growth=growth,
    )


def stock_levels(products: pd.DataFrame, method: str = "reorder_point", threshold: int = 100) -> pd.DataFrame:
    """Add the low-stock limit and a stock status to every product.

    method 'reorder_point' uses each product's own reorder point and falls back to the
    threshold when it has none. method 'threshold' uses the same limit for all products.
    """
    result = products.copy()
    if method == "reorder_point":
        result["low_stock_limit"] = result["reorder_point"].fillna(threshold)
    elif method == "threshold":
        result["low_stock_limit"] = float(threshold)
    else:
        raise ValueError("The low-stock method must be 'reorder_point' or 'threshold'.")
    stock = result["stock_quantity"]
    result["stock_status"] = HEALTHY
    result.loc[stock <= result["low_stock_limit"], "stock_status"] = LOW
    result.loc[stock == 0, "stock_status"] = OUT_OF_STOCK
    result.loc[stock.isna(), "stock_status"] = NO_RECORD
    result["stock_value"] = stock * result["unit_cost"]
    return result


def low_stock_products(levels: pd.DataFrame) -> pd.DataFrame:
    """Return products at or below their limit, the most urgent first."""
    low = levels[levels["stock_status"].isin([OUT_OF_STOCK, LOW])].copy()
    low["shortage"] = low["low_stock_limit"] - low["stock_quantity"]
    low["stock_ratio"] = low["stock_quantity"] / low["low_stock_limit"].where(low["low_stock_limit"] > 0)
    low = low.sort_values(["stock_ratio", "shortage", "product_id"], ascending=[True, False, True])
    return low.drop(columns="stock_ratio").reset_index(drop=True)


def inventory_summary(levels: pd.DataFrame) -> dict[str, float | int]:
    """Return the headline inventory figures."""
    counts = levels["stock_status"].value_counts()
    return {
        "products": len(levels),
        "units_in_stock": float(levels["stock_quantity"].sum()),
        "stock_value": float(levels["stock_value"].sum()),
        "out_of_stock": int(counts.get(OUT_OF_STOCK, 0)),
        "low_stock": int(counts.get(LOW, 0)),
        "in_stock": int(counts.get(HEALTHY, 0)),
        "no_record": int(counts.get(NO_RECORD, 0)),
    }


def stock_by_category(levels: pd.DataFrame) -> pd.DataFrame:
    """Return units and value in stock per category."""
    result = levels.groupby("product_category", as_index=False).agg(
        products=("product_id", "count"), units=("stock_quantity", "sum"), value=("stock_value", "sum"))
    return result.sort_values("units", ascending=False, ignore_index=True)
