"""Finance: what is left of the revenue after product costs and salaries."""

from __future__ import annotations

import pandas as pd

from src.analytics import by_month, counted_sales
from src.human_resources import other_yearly_pay

AMOUNTS = ["revenue", "product_cost", "gross_profit", "other_salaries", "result"]


def finance_by_month(sales: pd.DataFrame, employees: pd.DataFrame) -> pd.DataFrame:
    """Return one row per month: revenue - product cost = gross profit, - salaries = result.

    Salaries are an estimate: a twelfth of the yearly pay per full month, and less for a month
    that the data covers only in part. Production wages are left out, on the assumption that the
    product cost already contains the work of making the product.
    """
    months = by_month(sales)[["month", "revenue", "profit"]].rename(columns={"profit": "gross_profit"})
    if months.empty:
        return pd.DataFrame(columns=["month", *AMOUNTS])
    counted = counted_sales(sales)
    costs = counted.groupby(counted["order_date"].dt.to_period("M").dt.to_timestamp())["cost"].sum(min_count=1)
    months["product_cost"] = months["month"].map(costs)
    first, last = sales["order_date"].min(), sales["order_date"].max()
    starts = months["month"].clip(lower=first)
    ends = (months["month"] + pd.offsets.MonthEnd(0)).clip(upper=last)
    covered = ((ends - starts).dt.days + 1) / months["month"].dt.days_in_month
    months["other_salaries"] = other_yearly_pay(employees) / 12 * covered if len(employees) else float("nan")
    months["result"] = months["gross_profit"] - months["other_salaries"]
    return months[["month", *AMOUNTS]]


def finance_by_year(months: pd.DataFrame) -> pd.DataFrame:
    """Add the months up to calendar years."""
    years = months.assign(year=months["month"].dt.year)
    return years.groupby("year", as_index=False)[AMOUNTS].sum(min_count=1)


def finance_totals(months: pd.DataFrame) -> dict[str, float]:
    """Return the total of every amount. A missing amount stays empty."""
    return {name: float(months[name].sum(min_count=1)) for name in AMOUNTS}
