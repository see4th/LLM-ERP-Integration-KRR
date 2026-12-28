"""Rule-based recommendations. Each one shows the calculated evidence behind it."""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from src.analytics import SalesFilter, apply_filter, by_category, by_month, by_product, by_region
from src.business_intelligence import NO_RECORD, low_stock_products
from src.finance import finance_by_month, finance_totals
from src.formatting import money, month_name, number, percent
from src.procurement import by_supplier

# Limits that decide when a rule speaks up.
BEST_SELLER_COUNT = 20
LOW_MARGIN_PERCENT = 5.0
IMPORTANT_REVENUE_SHARE = 10.0
CONCENTRATION_SHARE = 60.0
REGION_FALL_PERCENT = -5.0
MONTH_FALL_PERCENT = -10.0
SLOW_MOVER_DAYS = 180
REFUSED_PERCENT = 10.0
IMPORTANT_SUPPLIERS = 20

PRIORITIES = {"High": 0, "Medium": 1, "Low": 2}


@dataclass(frozen=True)
class Recommendation:
    """Advice (title, action) kept separate from the calculated evidence."""

    priority: str
    area: str
    title: str
    evidence: str
    action: str


def _names(values: pd.Series, count: int = 3) -> str:
    return "; ".join(values.head(count))


def build_recommendations(sales: pd.DataFrame, levels: pd.DataFrame, symbol: str = "$",
                          employees: pd.DataFrame | None = None,
                          purchases: pd.DataFrame | None = None) -> list[Recommendation]:
    """Apply every rule to the last 12 months of data and return advice, most urgent first."""
    if sales.empty:
        return []
    found: list[Recommendation] = []
    last_day = sales["order_date"].max()
    year_start = last_day - pd.DateOffset(years=1) + pd.Timedelta(days=1)
    recent = apply_filter(sales, SalesFilter(start=year_start))
    before = apply_filter(sales, SalesFilter(
        start=year_start - pd.DateOffset(years=1), end=year_start - pd.Timedelta(days=1)))
    products = by_product(recent)

    best_sellers = products.nlargest(BEST_SELLER_COUNT, "units")
    urgent = low_stock_products(levels)
    urgent = urgent[urgent["product_id"].isin(best_sellers["product_id"])]
    if len(urgent):
        found.append(Recommendation(
            "High", "Inventory", "Restock best-selling products",
            f"{len(urgent)} of the {len(best_sellers)} best-selling products of the last 12 months "
            f"{'is at or below its' if len(urgent) == 1 else 'are at or below their'} low-stock limit: {_names(urgent['product_name'])}"
            f"{' and others' if len(urgent) > 3 else ''}.",
            "Reorder best sellers first and check whether their reorder points are high enough."))

    losses = products[products["profit"] < 0].sort_values("profit")
    if len(losses):
        found.append(Recommendation(
            "High", "Profit", "Review products sold at a loss",
            f"{len(losses)} products lost money in the last 12 months, {money(-losses['profit'].sum(), symbol)} "
            f"in total. The largest losses are {_names(losses['product_name'])}.",
            "Check the discounts, sales prices and purchase costs of these products."))

    categories = by_category(recent)
    total = categories["revenue"].sum()
    if total > 0:
        categories["share"] = categories["revenue"] / total * 100
        weak = categories[(categories["margin"] < LOW_MARGIN_PERCENT)
                          & (categories["share"] >= IMPORTANT_REVENUE_SHARE)]
        for row in weak.itertuples():
            found.append(Recommendation(
                "Medium", "Profit", f"Improve the margin of {row.product_category}",
                f"{row.product_category} brings in {percent(row.share)} of revenue in the last 12 months, "
                f"with a profit margin of {percent(row.margin)}.",
                "Negotiate purchase costs or limit discounts in this category."))
        top = categories.iloc[0]
        if len(categories) > 1 and top["share"] >= CONCENTRATION_SHARE:
            found.append(Recommendation(
                "Low", "Sales", "Reduce dependence on one category",
                f"{top['product_category']} makes up {percent(top['share'])} of revenue in the last 12 months.",
                "Promote the other categories, for example by offering them together with this one."))

    regions = by_region(recent).merge(by_region(before), on="region", suffixes=("", "_before"))
    if len(regions):
        regions = regions[regions["revenue_before"] > 0]
        regions["change"] = (regions["revenue"] / regions["revenue_before"] - 1) * 100
        falling = regions[regions["change"] <= REGION_FALL_PERCENT].sort_values("change")
        if len(falling):
            worst = falling.iloc[0]
            found.append(Recommendation(
                "Medium", "Sales", f"Look into falling sales in {worst['region']}",
                f"Revenue in {worst['region']} changed by {percent(worst['change'], signed=True)} compared with the "
                f"12 months before. {len(falling)} region{'s' if len(falling) > 1 else ''} fell by 5% or more.",
                "Ask the regional sales team what changed: customers, prices or availability."))

    months = by_month(sales)
    latest = months.iloc[-1] if len(months) else None
    if latest is not None and pd.notna(latest["growth"]) and latest["growth"] <= MONTH_FALL_PERCENT:
        found.append(Recommendation(
            "Medium", "Sales", "Check the drop in the latest month",
            f"Revenue in {month_name(latest['month'])} changed by {percent(latest['growth'], signed=True)} "
            f"compared with the month before. Data ends on {last_day:%Y-%m-%d}.",
            "First confirm that all orders of this month were imported, then look for a business reason."))

    recently_sold = apply_filter(sales, SalesFilter(start=last_day - pd.Timedelta(days=SLOW_MOVER_DAYS)))
    slow = levels[(levels["stock_quantity"] > 0) & ~levels["product_id"].isin(recently_sold["product_id"])]
    if len(slow):
        value = slow["stock_value"].sum()
        found.append(Recommendation(
            "Medium", "Inventory", "Clear stock that no longer sells",
            f"{len(slow)} products in stock had no sales in the last {SLOW_MOVER_DAYS} days. "
            f"They hold {number(slow['stock_quantity'].sum())} units worth {money(value, symbol)} at cost.",
            "Consider a clearance sale and stop reordering these products."))

    if employees is not None and len(employees):
        totals = finance_totals(finance_by_month(recent, employees))
        if totals["result"] < 0:
            found.append(Recommendation(
                "High", "Finance", "Bring salaries and gross profit into balance",
                f"In the last 12 months gross profit was {money(totals['gross_profit'], symbol)}, but salaries outside "
                f"production were about {money(totals['other_salaries'], symbol)} (estimate).",
                "Raise the margin of the main products first, then review the staff costs per department."))

    if purchases is not None and len(purchases):
        year = purchases[purchases["order_date"].between(year_start, last_day)]
        poor = by_supplier(year).head(IMPORTANT_SUPPLIERS)
        poor = poor[poor["returned_share"] >= REFUSED_PERCENT].sort_values("returned_share", ascending=False)
        if len(poor):
            worst = poor.iloc[0]
            found.append(Recommendation(
                "Medium", "Procurement", "Talk to suppliers about refused goods",
                f"{percent(worst['returned_share'])} of the units from {worst['supplier']} were refused at delivery in "
                f"the last 12 months. {len(poor)} of the {IMPORTANT_SUPPLIERS} biggest suppliers reached "
                f"{REFUSED_PERCENT:.0f}% or more.",
                "Agree on quality checks before delivery, or compare other suppliers."))

    unknown = int((levels["stock_status"] == NO_RECORD).sum())
    if unknown:
        found.append(Recommendation(
            "Low", "Data quality", "Complete the missing stock records",
            f"{unknown} of {len(levels)} products have no stock record, so low stock cannot be detected for them.",
            "Add their stock quantity to the ERP system and import the data again."))
    return sorted(found, key=lambda item: PRIORITIES[item.priority])
