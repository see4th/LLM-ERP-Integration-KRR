"""Procurement: what is bought from suppliers, and drafts of the next purchase orders."""

from __future__ import annotations

import pandas as pd

OPEN_STATUSES = ("Pending", "Approved")
REJECTED = "Rejected"
ORDER_NOW, ALREADY_ORDERED, NO_SUPPLIER = "Order now", "Wait for delivery", "No supplier known"


def counted_purchases(purchases: pd.DataFrame) -> pd.DataFrame:
    """Leave out rejected purchase orders, because nothing was bought."""
    return purchases[purchases["status"] != REJECTED]


def purchase_summary(purchases: pd.DataFrame) -> dict[str, float | int]:
    """Return the headline figures of the purchase orders."""
    counted = counted_purchases(purchases)
    received = float(counted["received"].sum())
    return {
        "orders": int(counted["purchase_id"].nunique()),
        "spending": float(counted["total"].sum()),
        "suppliers": int(counted["supplier"].nunique()),
        "open_orders": int(counted.loc[counted["status"].isin(OPEN_STATUSES), "purchase_id"].nunique()),
        "rejected_orders": int(purchases.loc[purchases["status"] == REJECTED, "purchase_id"].nunique()),
        "returned_share": float(counted["returned"].sum()) / received * 100 if received else 0.0,
    }


def by_supplier(purchases: pd.DataFrame) -> pd.DataFrame:
    """Return orders, spending and the share of refused goods per supplier, highest spending first."""
    result = counted_purchases(purchases).groupby("supplier", as_index=False).agg(
        orders=("purchase_id", "nunique"), spending=("total", "sum"), units=("quantity", "sum"),
        received=("received", "sum"), returned=("returned", "sum"))
    result["returned_share"] = result["returned"] / result["received"].where(result["received"] > 0) * 100
    return result.drop(columns=["received", "returned"]).sort_values(
        ["spending", "supplier"], ascending=[False, True], ignore_index=True)


def spending_by_month(purchases: pd.DataFrame) -> pd.DataFrame:
    """Return the value of the purchase orders per month. Months without orders are zero."""
    counted = counted_purchases(purchases)
    totals = counted.groupby(counted["order_date"].dt.to_period("M").dt.to_timestamp())["total"].sum()
    if totals.empty:
        return pd.DataFrame({"month": pd.Series(dtype="datetime64[ns]"), "spending": pd.Series(dtype="float64")})
    months = pd.date_range(totals.index.min(), totals.index.max(), freq="MS", name="month")
    return totals.reindex(months, fill_value=0.0).rename("spending").reset_index()


def reorder_plan(levels: pd.DataFrame, purchases: pd.DataFrame, plan_ahead: float = 0) -> pd.DataFrame:
    """Draft the next purchase orders for products that are low on stock.

    plan_ahead also includes products up to that many percent above their limit. A product
    with units still to arrive from an open purchase order is not ordered again. The quantity is the usual (median)
    quantity of earlier orders and at least enough to reach twice the limit. Nothing is
    ordered automatically: a person checks the draft and sends it.
    """
    low = levels[levels["stock_quantity"] <= levels["low_stock_limit"] * (1 + plan_ahead / 100)]
    history = counted_purchases(purchases).sort_values(["order_date", "purchase_id"])
    rows = []
    for product in low.sort_values(["stock_quantity", "product_id"]).itertuples():
        earlier = history[history["product_id"] == product.product_id]
        open_lines = earlier[earlier["status"].isin(OPEN_STATUSES)]
        on_order = float((open_lines["quantity"] - open_lines["received"]).clip(lower=0).sum())
        row = {"product_id": product.product_id, "product_name": product.product_name,
               "stock_quantity": product.stock_quantity, "low_stock_limit": product.low_stock_limit,
               "on_order": on_order, "next_step": ALREADY_ORDERED if on_order else NO_SUPPLIER,
               "supplier": earlier["supplier"].iloc[-1] if len(earlier) else product.supplier,
               "order_quantity": float("nan"), "unit_price": float("nan")}
        if not on_order and len(earlier):
            needed = 2 * product.low_stock_limit - product.stock_quantity
            row.update(next_step=ORDER_NOW, unit_price=float(earlier["unit_price"].iloc[-1]),
                       order_quantity=max(float(earlier["quantity"].median()), needed))
        rows.append(row)
    plan = pd.DataFrame(rows, columns=["product_id", "product_name", "stock_quantity", "low_stock_limit", "on_order",
                                       "next_step", "supplier", "order_quantity", "unit_price"])
    plan["order_value"] = plan["order_quantity"].astype("float64") * plan["unit_price"].astype("float64")
    return plan
