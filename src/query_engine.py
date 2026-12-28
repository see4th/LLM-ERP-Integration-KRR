"""Understand questions and run approved, read-only business functions.

The language model (or, in demo mode, the keyword rules below) can only choose a
function from TOOLS and suggest its parameters. Every parameter is checked here
before anything runs. No SQL or code from the model is ever executed.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import cached_property

import pandas as pd

from src import analytics, business_intelligence as bi, finance, human_resources as hr, procurement
from src.analytics import METRICS, SalesFilter
from src.company_records import EMPLOYEE_COLUMNS, PURCHASE_COLUMNS
from src.formatting import day, money, month_name, number, percent
from src.glossary import search_glossary
from src.recommendations import Recommendation, build_recommendations
from src.schema import ARAB_COUNTRIES, UNKNOWN

PERIODS = ["all", "this_month", "last_month", "this_quarter", "last_quarter", "this_year", "last_year",
           "last_3_months", "last_6_months", "last_12_months"]
KPI_FOCUS = ["revenue", "orders", "average_order_value", "profit", "margin", "units", "growth"]
PRODUCT_FIGURES = {"price": "sale_price", "cost": "unit_cost", "price_minus_cost": "price_minus_cost",
                   "stock": "stock_quantity", "stock_value": "stock_value"}
FIGURE_NAMES = {"price": "selling price", "cost": "unit cost", "price_minus_cost": "price minus cost",
                "stock": "units in stock", "stock_value": "stock value"}
CUSTOMER_COLUMNS = ["customer_id", "customer_name", "region"]
MAX_ROWS = 20


class QueryError(ValueError):
    """Raised when a request has invalid parameters, with a message for the user."""


@dataclass
class BusinessData:
    """The data and rules that the functions work on."""

    sales: pd.DataFrame
    products: pd.DataFrame
    low_stock_method: str = "reorder_point"
    low_stock_threshold: int = 100
    currency: str = "$"
    employees: pd.DataFrame = field(default_factory=lambda: pd.DataFrame(columns=EMPLOYEE_COLUMNS))
    purchases: pd.DataFrame = field(default_factory=lambda: pd.DataFrame(columns=PURCHASE_COLUMNS))
    customers: pd.DataFrame = field(default_factory=lambda: pd.DataFrame(columns=CUSTOMER_COLUMNS))

    @cached_property
    def last_day(self) -> pd.Timestamp:
        return self.sales["order_date"].max()

    @cached_property
    def first_day(self) -> pd.Timestamp:
        return self.sales["order_date"].min()

    @cached_property
    def regions(self) -> list[str]:
        return sorted(self.sales["region"].unique())

    @cached_property
    def categories(self) -> list[str]:
        return sorted(self.sales["product_category"].unique())

    @cached_property
    def levels(self) -> pd.DataFrame:
        return bi.stock_levels(self.products, self.low_stock_method, self.low_stock_threshold)

    @cached_property
    def prices(self) -> pd.DataFrame:
        """Every product with its stock and selling price. Without a stored price, the latest sale gives it."""
        table, latest = self.levels.copy(), self.sales.drop_duplicates("product_id", keep="last")
        table["sale_price"] = table["sale_price"].fillna(
            table["product_id"].map(latest.set_index("product_id")["unit_price"]))
        table["price_minus_cost"] = table["sale_price"] - table["unit_cost"]
        return table


@dataclass
class ToolResult:
    """The calculated answer of one function. Python produced every number in it."""

    tool: str
    title: str
    period: str
    facts: list[str]
    table: pd.DataFrame | None = None
    chart: str | None = None
    recommendations: list[Recommendation] = field(default_factory=list)
    # Facts about single customers are shown to the user. They and the table never go to the AI service.
    private_facts: list[str] = field(default_factory=list)

    def for_model(self) -> dict[str, object]:
        """Return the summary sent to the language model: totals only, no customer rows."""
        content: dict[str, object] = {"title": self.title, "period": self.period, "facts": self.facts}
        if self.table is not None and not self.private_facts:
            rows = self.table.head(MAX_ROWS).copy()
            for column in rows.select_dtypes("datetime"):
                rows[column] = rows[column].dt.strftime("%Y-%m-%d")
            numeric = rows.select_dtypes("number").columns
            rows[numeric] = rows[numeric].round(2)
            content["rows"] = rows.astype(object).where(rows.notna(), None).to_dict("records")
        if self.recommendations:
            content["recommendations"] = [vars(item) for item in self.recommendations]
        return content


# ---------------------------------------------------------------- parameters

def resolve_period(data: BusinessData, period: str = "all", start_date: str | None = None,
                   end_date: str | None = None) -> tuple[pd.Timestamp | None, pd.Timestamp | None, str]:
    """Turn a period into dates. 'This month' means the latest month in the data."""
    if start_date or end_date:
        try:
            start = pd.Timestamp(start_date) if start_date else data.first_day
            end = pd.Timestamp(end_date) if end_date else data.last_day
        except (ValueError, TypeError) as error:
            raise QueryError("Dates must look like 2025-01-31.") from error
        start, end = start.tz_localize(None).normalize(), end.tz_localize(None).normalize()
        if pd.isna(start) or pd.isna(end) or start > end:
            raise QueryError("The start date must be before the end date.")
        whole_month = start.day == 1 and end == start + pd.offsets.MonthEnd(0)
        if whole_month:
            return start, end, month_name(start)
        if start.is_year_start and end == start + pd.offsets.YearEnd(0):
            return start, end, str(start.year)
        return start, end, f"{day(start)} to {day(end)}"

    last, month = data.last_day, data.last_day.to_period("M").to_timestamp()
    if period == "all":
        return None, None, f"{day(data.first_day)} to {day(last)} (all data)"
    if period == "this_month":
        return month, last, f"{month_name(month)} (latest month in the data)"
    if period == "last_month":
        start = month - pd.DateOffset(months=1)
        return start, month - pd.Timedelta(days=1), f"{month_name(start)} (month before the latest in the data)"
    if period == "this_quarter":
        start = last.to_period("Q").to_timestamp()
        return start, last, f"Q{last.quarter} {last.year} (latest quarter in the data)"
    if period == "last_quarter":
        start = last.to_period("Q").to_timestamp() - pd.DateOffset(months=3)
        return start, start + pd.offsets.QuarterEnd(0), (
            f"Q{start.quarter} {start.year} (quarter before the latest in the data)")
    if period == "this_year":
        return pd.Timestamp(last.year, 1, 1), last, f"{last.year} until {day(last)} (latest year in the data)"
    if period == "last_year":
        year = last.year - 1
        return pd.Timestamp(year, 1, 1), pd.Timestamp(year, 12, 31), str(year)
    match = re.fullmatch(r"last_(\d{1,2})_months", str(period))
    if match and 1 <= int(match.group(1)) <= 60:
        count = int(match.group(1))
        start = month - pd.DateOffset(months=count - 1)
        return start, last, f"{day(start)} to {day(last)} (latest {count} months in the data)"
    raise QueryError(f"Unknown period: {period!r}.")


def _choices(values: object, allowed: list[str], label: str) -> tuple[str, ...]:
    """Accept only names that exist in the data, ignoring upper and lower case."""
    if not values:
        return ()
    if not isinstance(values, (list, tuple)):
        values = [values]
    known = {name.lower(): name for name in allowed}
    chosen = []
    for value in values:
        name = known.get(str(value).strip().lower())
        if name is None and label == "region" and str(value).strip().title() in ARAB_COUNTRIES:
            raise QueryError(f"There are no sales in {str(value).strip().title()} yet. "
                             f"Regions with sales: {', '.join(allowed)}.")
        if name is None:
            raise QueryError(f"There is no {label} called {value!r}. Available: {', '.join(allowed)}.")
        chosen.append(name)
    return tuple(dict.fromkeys(chosen))


def _select(data: BusinessData, arguments: dict) -> tuple[pd.DataFrame, str]:
    """Return the matching sales and a text that describes the selection."""
    start, end, label = resolve_period(
        data, arguments.get("period") or "all", arguments.get("start_date"), arguments.get("end_date"))
    regions = _choices(arguments.get("regions"), data.regions, "region")
    categories = _choices(arguments.get("categories"), data.categories, "category")
    selected = analytics.apply_filter(data.sales, SalesFilter(start, end, regions, categories))
    if selected.empty:
        raise QueryError(f"There are no sales for {label}"
                         f"{' in ' + ', '.join(regions + categories) if regions or categories else ''}. "
                         f"The data covers {day(data.first_day)} to {day(data.last_day)}.")
    extra = ", ".join(regions + categories)
    return selected, f"{label}, {extra}" if extra else label


def _metric(arguments: dict) -> str:
    metric = arguments.get("metric") or "revenue"
    if not isinstance(metric, str) or metric not in METRICS:
        raise QueryError(f"The metric must be one of {', '.join(METRICS)}.")
    return metric


def _count(arguments: dict, default: int) -> int:
    try:
        return max(1, min(MAX_ROWS, int(arguments.get("count") or default)))
    except (TypeError, ValueError) as error:
        raise QueryError("The number of results must be a whole number.") from error


def _metric_text(metric: str, value: float, currency: str) -> str:
    if metric == "margin":
        return percent(value)
    return money(value, currency) if metric in ("revenue", "profit") else number(value)


# ----------------------------------------------------------------- functions

def get_kpis(data: BusinessData, arguments: dict) -> ToolResult:
    selected, label = _select(data, arguments)
    kpis, symbol = bi.sales_kpis(selected), data.currency
    facts = {
        "revenue": f"Total revenue is {money(kpis.total_revenue, symbol)}.",
        "orders": f"There are {number(kpis.total_orders)} orders.",
        "average_order_value": f"The average order value is {money(kpis.average_order_value, symbol, 2)}.",
        "profit": f"Total profit is {money(kpis.total_profit, symbol)}."
        if kpis.total_profit is not None else "Profit cannot be calculated because the data has no costs.",
        "margin": f"The profit margin is {percent(kpis.profit_margin)}."
        if kpis.profit_margin is not None else "The profit margin cannot be calculated because the data has no costs.",
        "units": f"{number(kpis.units_sold)} units were sold.",
    }
    # Growth of the last month in the period, compared with the calendar month before it.
    regions = _choices(arguments.get("regions"), data.regions, "region")
    categories = _choices(arguments.get("categories"), data.categories, "category")
    months = analytics.by_month(analytics.apply_filter(
        data.sales, SalesFilter(end=selected["order_date"].max(), regions=regions, categories=categories)))
    if len(months) and pd.notna(months.iloc[-1]["growth"]):
        latest = months.iloc[-1]
        facts["growth"] = (f"Revenue in {month_name(latest['month'])} changed by "
                           f"{percent(latest['growth'], signed=True)} compared with the month before.")
    focus = arguments.get("focus")
    if focus and focus not in KPI_FOCUS:
        raise QueryError(f"The focus must be one of {', '.join(KPI_FOCUS)}.")
    ordered = ([facts.pop(focus)] if focus in facts else []) + list(facts.values())
    if kpis.cost_coverage is not None and 0 < kpis.cost_coverage < 99.95:
        ordered.append(f"Costs are known for {percent(kpis.cost_coverage)} of revenue; "
                       "profit and margin use only that part.")
    return ToolResult("get_kpis", "Key figures", label, ordered)


def rank_products(data: BusinessData, arguments: dict) -> ToolResult:
    selected, label = _select(data, arguments)
    metric, count = _metric(arguments), _count(arguments, 5)
    best = (arguments.get("order") or "best") != "worst"
    table = analytics.rank_products(selected, metric, count, best)
    if table.empty:
        raise QueryError("Profit cannot be ranked because the data has no costs.")
    first, name = table.iloc[0], METRICS[metric].lower()
    facts = [f"{first['product_name']} ranks {'first' if best else 'last'} by {name}: "
             f"{_metric_text(metric, first[metric], data.currency)}."]
    if len(table) > 1:
        rest = "; ".join(f"{row.product_name} ({_metric_text(metric, getattr(row, metric), data.currency)})"
                         for row in table.iloc[1:5].itertuples())
        facts.append(f"Next: {rest}.")
    if not best:
        facts.append("Only products with at least one sale in the period are ranked.")
    title = f"{'Top' if best else 'Lowest'} {len(table)} products by {name}"
    return ToolResult("rank_products", title, label, facts, table, f"products:{metric}")


def product_details(data: BusinessData, arguments: dict) -> ToolResult:
    """Sales and stock of one product, or of all sizes and colours that share a name."""
    wanted = " ".join(str(arguments.get("product") or "").lower().split())
    if not wanted:
        raise QueryError("Which product? Give its name or ID.")
    names, ids = data.levels["product_name"].str.lower(), data.levels["product_id"].str.lower()
    for match in (ids == wanted, names == wanted, names.str.startswith(wanted), names.str.contains(wanted, regex=False)):
        if match.any():
            break
    else:
        raise QueryError(f"There is no product called {arguments['product']!r}.")
    found = data.levels[match]
    selected, label = _select(data, {key: value for key, value in arguments.items() if key != "product"})
    table = analytics.by_product(selected[selected["product_id"].isin(found["product_id"])])
    title = found.iloc[0]["product_name"] if len(found) == 1 else f"{len(found)} products matching '{arguments['product']}'"
    if len(table):
        profit = table["profit"].sum(min_count=1)
        facts = [f"{number(table['units'].sum())} units were sold for {money(table['revenue'].sum(), data.currency)}."]
        if pd.notna(profit):
            facts.append(f"Profit is {money(profit, data.currency)}.")
    else:
        facts = ["There are no counted sales of this product in the period."]
    priced = data.prices[match]
    if len(found) == 1:
        one = priced.iloc[0]
        if pd.notna(one["sale_price"]):
            facts.append(f"The selling price is {money(one['sale_price'], data.currency, 2)}"
                         + (f" and the unit cost is {money(one['unit_cost'], data.currency, 2)}."
                            if pd.notna(one["unit_cost"]) else ". The unit cost is not known."))
        facts.append(f"The supplier is {one['supplier']}." if one["supplier"] != UNKNOWN else "The supplier is not known.")
    elif priced["sale_price"].notna().any():
        low, high = priced["sale_price"].min(), priced["sale_price"].max()
        facts.append(f"The selling price is {money(low, data.currency, 2)}." if low == high else
                     f"Selling prices go from {money(low, data.currency, 2)} to {money(high, data.currency, 2)}.")
    stock = found["stock_quantity"]
    if stock.notna().any():
        facts.append(f"Current stock is {number(stock.sum())} units"
                     + (f" ({found.iloc[0]['stock_status'].lower()})." if len(found) == 1 else "."))
    else:
        facts.append("There is no stock record.")
    return ToolResult("product_details", title, label, facts, table if len(table) else None,
                      "products:revenue" if len(table) > 1 else None)


def list_products(data: BusinessData, arguments: dict) -> ToolResult:
    """Products ordered by selling price, cost, price minus cost, or stock."""
    figure, order = arguments.get("by") or "price", arguments.get("order") or "highest"
    if not isinstance(figure, str) or figure not in PRODUCT_FIGURES:
        raise QueryError(f"Products can be listed by {', '.join(PRODUCT_FIGURES)}.")
    if order not in ("highest", "lowest"):
        raise QueryError("The order must be highest or lowest.")
    column, name, count = PRODUCT_FIGURES[figure], FIGURE_NAMES[figure], _count(arguments, 5)
    products = _by_category(data, arguments, data.prices)
    known = products.dropna(subset=[column]).sort_values(
        [column, "product_name"], ascending=[order == "lowest", True], ignore_index=True)
    if known.empty:
        raise QueryError(f"The {name} of these products is not known.")

    def text(value: float) -> str:
        return number(value) if figure == "stock" else money(value, data.currency, 2)

    first = known.iloc[0]
    same = int((known[column] == first[column]).sum()) - 1
    most = {"highest": "most", "lowest": "fewest"}[order] if figure == "stock" else order
    facts = [f"{first['product_name']} has the {most} {name}: {text(first[column])}."
             + (f" The same is true for {same} other product{'s' if same > 1 else ''}." if same else "")]
    if len(known) > 1:
        facts.append("Next: " + "; ".join(f"{row['product_name']} ({text(row[column])})"
                                          for _, row in known.iloc[1:5].iterrows()) + ".")
        facts.append(f"The average {name} of {len(known)} products is {text(known[column].mean())}.")
    if len(known) < len(products):
        facts.append(f"The {name} of {len(products) - len(known)} products is not known.")
    unsold = int((~products["product_id"].isin(data.sales["product_id"])).sum())
    facts.append(f"{unsold} of these products have never been sold." if unsold
                 else "All of these products have been sold at least once.")
    if figure in ("price", "price_minus_cost"):
        facts.append("The selling price is the one saved for the product, or else the price in its latest sale before discount.")
    columns = ["product_name", "product_category", "sale_price", "unit_cost", "price_minus_cost", "stock_quantity"]
    columns += ["stock_value"] if figure == "stock_value" else []
    categories = _choices(arguments.get("categories"), data.categories, "category")
    return ToolResult("list_products", f"Products with the {most} {name}", ", ".join(("Current products", *categories)),
                      facts, known[columns].head(count))


def customer_summary(data: BusinessData, arguments: dict) -> ToolResult:
    """Number of customers and the biggest ones. Single customers stay inside the application."""
    selected, label = _select(data, arguments)
    counted = analytics.counted_sales(selected)
    counted = counted[counted["customer_id"] != UNKNOWN]
    if counted.empty:
        raise QueryError("There are no counted sales with a known customer in this selection.")
    table = counted.groupby("customer_id", as_index=False).agg(
        orders=("order_id", "nunique"), revenue=("total_revenue", "sum"), region=("region", "last"))
    table = table.sort_values(["revenue", "customer_id"], ascending=[False, True], ignore_index=True)
    names = data.customers.set_index("customer_id")["customer_name"]
    table.insert(1, "customer_name", table["customer_id"].map(names).astype(object))
    first, several = table.iloc[0], int((table["orders"] > 1).sum())
    facts = [
        f"{number(len(table))} customers bought something.",
        f"A customer spent {money(table['revenue'].mean(), data.currency, 2)} on average.",
        f"{number(several)} customers ({percent(several / len(table) * 100)}) ordered more than once.",
        f"The biggest customer spent {money(first['revenue'], data.currency)} in {number(first['orders'])} orders.",
    ]
    if len(data.customers) and not set(arguments) - {"count"}:
        facts.insert(0, f"{number(len(data.customers))} customers are registered.")
    who = f"{first['customer_name']} ({first['customer_id']})" if pd.notna(first["customer_name"]) \
        else f"customer number {first['customer_id']}"
    if table["customer_name"].isna().all():  # the included data has numbers only
        table = table.drop(columns="customer_name")
    return ToolResult("customer_summary", "Customers with the highest revenue", label, facts,
                      table.head(_count(arguments, 10)),
                      private_facts=[f"The biggest customer is {who} in {first['region']}."])


def order_summary(data: BusinessData, arguments: dict) -> ToolResult:
    """Order statuses, the largest orders, the best day and the average discount."""
    selected, label = _select(data, arguments)
    counted = analytics.counted_sales(selected)
    lost = selected["order_id"].nunique() - counted["order_id"].nunique()
    statuses = selected.groupby("order_status")["order_id"].nunique().sort_values(ascending=False)
    facts = [f"There are {number(selected['order_id'].nunique())} orders. By status: "
             + "; ".join(f"{status}: {number(count)}" for status, count in statuses.items()) + ".",
             f"{number(lost) if lost else 'No'} {'order is' if lost == 1 else 'orders are'} "
             f"cancelled, rejected or returned{' and not counted as sales' if lost else ''}."]
    table = None
    if len(counted):
        table = counted.groupby("order_id", as_index=False).agg(
            order_date=("order_date", "first"), region=("region", "first"), units=("quantity", "sum"),
            revenue=("total_revenue", "sum")).sort_values(["revenue", "order_id"], ascending=[False, True], ignore_index=True)
        first, days = table.iloc[0], counted.groupby("order_date")["total_revenue"].sum()
        before = (counted["quantity"] * counted["unit_price"]).sum()
        given = before - counted["total_revenue"].sum()
        facts += [
            f"The largest order is number {first['order_id']} from {day(first['order_date'])}: "
            f"{money(first['revenue'], data.currency, 2)}.",
            f"The best day is {day(days.idxmax())} with {money(days.max(), data.currency)} revenue.",
            f"Discounts are {percent(given / before * 100 if before else 0)} of the price on average: "
            f"{money(given, data.currency)} in total.",
        ]
        table = table.head(_count(arguments, 5))
    return ToolResult("order_summary", "Orders", label, facts, table)


def compare_regions(data: BusinessData, arguments: dict) -> ToolResult:
    return _compare(data, arguments, "region", analytics.by_region, "regions")


def compare_categories(data: BusinessData, arguments: dict) -> ToolResult:
    return _compare(data, arguments, "product_category", analytics.by_category, "categories")


def _compare(data: BusinessData, arguments: dict, column: str, summarise: Callable, plural: str) -> ToolResult:
    selected, label = _select(data, arguments)
    metric = _metric(arguments)
    table = summarise(selected).dropna(subset=[metric]).sort_values(metric, ascending=False, ignore_index=True)
    if table.empty:
        raise QueryError("Profit cannot be compared because the data has no costs.")
    first, last, name = table.iloc[0], table.iloc[-1], METRICS[metric].lower()
    facts = [f"{first[column]} ranks first by {name}: {_metric_text(metric, first[metric], data.currency)}."]
    if len(table) > 1:
        facts.append(f"{last[column]} ranks last by {name}: {_metric_text(metric, last[metric], data.currency)}.")
        margins = table.dropna(subset=["margin"])
        if len(margins):
            top = margins.loc[margins["margin"].idxmax()]
            facts.append(f"{top[column]} has the best profit margin: {percent(top['margin'])}.")
    return ToolResult(f"compare_{plural}", f"{METRICS[metric]} by {column.replace('product_', '')}", label,
                      facts, table, f"{plural}:{metric}")


def monthly_trend(data: BusinessData, arguments: dict) -> ToolResult:
    selected, label = _select(data, arguments)
    table = analytics.by_month(selected)
    if table.empty:
        raise QueryError("There are no counted sales in this period.")
    high, low, last = table.loc[table["revenue"].idxmax()], table.loc[table["revenue"].idxmin()], table.iloc[-1]
    facts = [
        f"The best month is {month_name(high['month'])} with {money(high['revenue'], data.currency)} revenue.",
        f"The weakest month is {month_name(low['month'])} with {money(low['revenue'], data.currency)}.",
        f"Average monthly revenue is {money(table['revenue'].mean(), data.currency)} over {len(table)} months.",
    ]
    if len(table) == 1:
        facts = [f"Revenue in {month_name(last['month'])} is {money(last['revenue'], data.currency)}."]
    if pd.notna(last["growth"]):
        facts.append(f"The latest month, {month_name(last['month'])}, changed by "
                     f"{percent(last['growth'], signed=True)} compared with the month before.")
    # The model receives at most MAX_ROWS rows, so keep the most recent months for the table.
    return ToolResult("monthly_trend", "Monthly sales trend", label, facts,
                      table.sort_values("month", ascending=False, ignore_index=True), "trend")


def yearly_results(data: BusinessData, arguments: dict) -> ToolResult:
    selected, label = _select(data, arguments)
    table = analytics.by_year(selected)
    best = table.loc[table["revenue"].idxmax()]
    facts = [f"The best year is {int(best['year'])} with {money(best['revenue'], data.currency)} revenue."]
    if 1 < len(table) <= 6:
        facts.append("Revenue by year: " + "; ".join(
            f"{int(row.year)}: {money(row.revenue, data.currency)}" for row in table.itertuples()) + ".")
    first, last = selected["order_date"].min(), selected["order_date"].max()
    partial = [str(value.year) for value, is_edge in
               ((first, not first.is_year_start), (last, not last.is_year_end)) if is_edge]
    if partial:
        facts.append(f"Not a full year in this selection: {', '.join(dict.fromkeys(partial))}.")
    return ToolResult("yearly_results", "Results by year", label, facts, table, "years")


def get_low_stock(data: BusinessData, arguments: dict) -> ToolResult:
    low = _by_category(data, arguments, bi.low_stock_products(data.levels))
    count = _count(arguments, 10)
    empty = int((low["stock_status"] == bi.OUT_OF_STOCK).sum())
    facts = [f"{len(low)} products are at or below their low-stock limit; {empty} of them are out of stock."]
    if len(low):
        first = low.iloc[0]
        facts.append(f"The most urgent is {first['product_name']}: {number(first['stock_quantity'])} in stock, "
                     f"limit {number(first['low_stock_limit'])}.")
    unknown = int((data.levels["stock_status"] == bi.NO_RECORD).sum())
    if unknown:
        facts.append(f"{unknown} products have no stock record and cannot be checked.")
    columns = ["product_id", "product_name", "product_category", "supplier", "stock_quantity",
               "low_stock_limit", "shortage", "stock_status"]
    return ToolResult("get_low_stock", "Low-stock products", "Current stock", facts,
                      low[columns].head(count) if len(low) else None)


def get_inventory(data: BusinessData, arguments: dict) -> ToolResult:
    levels = _by_category(data, arguments, data.levels)
    summary = bi.inventory_summary(levels)
    facts = [
        f"There are {number(summary['units_in_stock'])} units in stock across {summary['products']} products.",
        f"The stock is worth {money(summary['stock_value'], data.currency)} at the latest unit cost.",
        f"{summary['in_stock']} products are well stocked, {summary['low_stock']} are low, "
        f"{summary['out_of_stock']} are out of stock and {summary['no_record']} have no stock record.",
    ]
    return ToolResult("get_inventory", "Inventory overview", "Current stock", facts,
                      bi.stock_by_category(levels), "stock")


def _by_category(data: BusinessData, arguments: dict, levels: pd.DataFrame) -> pd.DataFrame:
    categories = _choices(arguments.get("categories"), data.categories, "category")
    return levels[levels["product_category"].isin(categories)] if categories else levels


def get_recommendations(data: BusinessData, arguments: dict) -> ToolResult:
    advice = build_recommendations(data.sales, data.levels, data.currency, data.employees, data.purchases)
    facts = [item.evidence for item in advice] or ["No rule found a problem in the current data."]
    return ToolResult("get_recommendations", "Findings behind the recommendations",
                      f"12 months until {day(data.last_day)}", facts, recommendations=advice)


def finance_summary(data: BusinessData, arguments: dict) -> ToolResult:
    """Revenue, product cost, gross profit, salaries and result of the whole company."""
    selected, label = _select(data, arguments)
    months = finance.finance_by_month(selected, data.employees)
    if months.empty:
        raise QueryError("There are no counted sales in this period.")
    totals, symbol = finance.finance_totals(months), data.currency
    if pd.isna(totals["gross_profit"]):
        raise QueryError("The result cannot be calculated because the data has no costs.")
    facts = [f"Revenue is {money(totals['revenue'], symbol)} and the products cost "
             f"{money(totals['product_cost'], symbol)}, so gross profit is {money(totals['gross_profit'], symbol)}."]
    if len(data.employees):
        facts += [f"Salaries outside production are about {money(totals['other_salaries'], symbol)} (estimate).",
                  f"The estimated result after salaries is {money(totals['result'], symbol)}.",
                  "Rent, tax, interest and other costs are not in the data."]
    else:
        facts.append("There are no staff records, so salaries are not included.")
    return ToolResult("finance_summary", "Finance summary", label, facts, finance.finance_by_year(months), "finance")


def staff_summary(data: BusinessData, arguments: dict) -> ToolResult:
    """Staff and pay per department. Single employees are never shown."""
    if data.employees.empty:
        raise QueryError("The data has no staff records.")
    summary, table = hr.staff_summary(data.employees, data.last_day), hr.by_department(data.employees)
    highest = table.loc[table["hourly_rate"].idxmax()]
    facts = [
        f"The company has {number(summary['employees'])} employees in {summary['departments']} departments.",
        f"The largest department is {table.iloc[0]['department']} with {number(table.iloc[0]['employees'])} employees.",
        f"Yearly pay is about {money(summary['yearly_pay'], data.currency)} "
        f"(estimate: hourly rate x {hr.HOURS_PER_YEAR:,} hours).",
        f"The average hourly rate is {money(summary['hourly_rate'], data.currency, 2)}. {highest['department']} has the "
        f"highest average: {money(highest['hourly_rate'], data.currency, 2)}.",
        f"Employees have worked here for {summary['years_employed']:.1f} years on average.",
    ]
    return ToolResult("staff_summary", "Staff by department", "Current staff", facts, table, "staff")


def purchase_summary(data: BusinessData, arguments: dict) -> ToolResult:
    """Purchase orders and suppliers in a period."""
    if data.purchases.empty:
        raise QueryError("The data has no purchase orders.")
    start, end, label = resolve_period(
        data, arguments.get("period") or "all", arguments.get("start_date"), arguments.get("end_date"))
    dates = data.purchases["order_date"]
    if start is None:
        start, end = dates.min(), dates.max()
        label = f"{day(start)} to {day(end)} (all purchase orders)"
    selected = data.purchases[dates.between(start, end)]
    summary, table = procurement.purchase_summary(selected), procurement.by_supplier(selected)
    if table.empty:
        raise QueryError(f"There are no purchase orders for {label}.")
    first, symbol = table.iloc[0], data.currency
    facts = [
        f"{number(summary['orders'])} purchase orders with {summary['suppliers']} suppliers are worth "
        f"{money(summary['spending'], symbol)}.",
        f"The biggest supplier is {first['supplier']} with {money(first['spending'], symbol)}.",
        f"{number(summary['open_orders'])} orders are still open (pending or approved). "
        f"{number(summary['rejected_orders'])} rejected orders are not counted.",
        f"{percent(summary['returned_share'])} of the received units were refused at delivery.",
    ]
    return ToolResult("purchase_summary", "Purchases by supplier", label, facts,
                      table.head(_count(arguments, 10)), "suppliers")


def draft_purchase_orders(data: BusinessData, arguments: dict) -> ToolResult:
    """Draft the purchase orders for products that are low on stock. Nothing is sent."""
    if data.purchases.empty:
        raise QueryError("The data has no purchase orders, so prices and usual quantities are not known.")
    ahead = arguments.get("plan_ahead_percent") or 0
    if isinstance(ahead, bool) or not isinstance(ahead, (int, float)) or not 0 <= ahead <= 100:
        raise QueryError("Planning ahead must be a number between 0 and 100 percent.")
    plan = procurement.reorder_plan(data.levels, data.purchases, ahead)
    steps = plan["next_step"].value_counts()
    limit = f"at most {ahead:g}% above their low-stock limit" if ahead else "at or below their low-stock limit"
    facts = [
        f"{len(plan)} products are {limit}.",
        f"{steps.get(procurement.ORDER_NOW, 0)} should be ordered now, for {money(plan['order_value'].sum(), data.currency)}.",
        f"{steps.get(procurement.ALREADY_ORDERED, 0)} are still to be delivered, so they are not ordered twice.",
        f"No earlier purchase order was found for {steps.get(procurement.NO_SUPPLIER, 0)}, so a person must choose the supplier.",
        "This is a draft. A person must check it and send the orders.",
    ]
    return ToolResult("draft_purchase_orders", "Draft purchase orders", "Current stock", facts,
                      plan if len(plan) else None)


def define_term(data: BusinessData, arguments: dict) -> ToolResult:
    entries = search_glossary(str(arguments.get("term") or ""))
    if not entries:
        raise QueryError("This term is not in the glossary.")
    return ToolResult("define_term", "Definition", "Glossary",
                      [f"{entry['term']}: {entry['definition']}" for entry in entries[:1]])


# ------------------------------------------------------------------ registry

_SELECTION = {
    "period": {"type": "string", "enum": PERIODS,
               "description": "Relative period, counted from the last date in the data."},
    "start_date": {"type": "string", "description": "First day, YYYY-MM-DD. Overrides period."},
    "end_date": {"type": "string", "description": "Last day, YYYY-MM-DD. Overrides period."},
    "regions": {"type": "array", "items": {"type": "string"}, "description": "Limit to these regions."},
    "categories": {"type": "array", "items": {"type": "string"}, "description": "Limit to these categories."},
}
_METRIC = {"metric": {"type": "string", "enum": list(METRICS), "description": "What to measure."}}
_PERIOD = {name: _SELECTION[name] for name in ("period", "start_date", "end_date")}
_COUNT = {"count": {"type": "integer", "minimum": 1, "maximum": MAX_ROWS, "description": "Number of rows."}}
_CATEGORIES = {"categories": _SELECTION["categories"]}


@dataclass(frozen=True)
class Tool:
    """An approved function with the description that the language model sees."""

    run: Callable[[BusinessData, dict], ToolResult]
    description: str
    parameters: dict


TOOLS: dict[str, Tool] = {
    "get_kpis": Tool(get_kpis, "Total revenue, orders, average order value, profit, margin, units and growth.",
                     {**_SELECTION, "focus": {"type": "string", "enum": KPI_FOCUS,
                                              "description": "The figure the user asked about."}}),
    "rank_products": Tool(rank_products, "Best or worst products by revenue, profit, margin, units or orders.",
                          {**_SELECTION, **_METRIC, **_COUNT,
                           "order": {"type": "string", "enum": ["best", "worst"]}}),
    "product_details": Tool(product_details, "Selling price, unit cost, supplier, sales, profit and stock of one named product.",
                            {**_SELECTION, "product": {"type": "string", "description": "Product name or ID."}}),
    "list_products": Tool(list_products, "Cheapest or most expensive products, highest or lowest unit cost, price minus "
                          "cost, or stock per product. Also gives the average price and the number never sold.",
                          {**_CATEGORIES, **_COUNT,
                           "by": {"type": "string", "enum": list(PRODUCT_FIGURES), "description": "What to list by."},
                           "order": {"type": "string", "enum": ["highest", "lowest"]}}),
    "customer_summary": Tool(customer_summary, "Number of customers, average spending, repeat customers and the biggest "
                             "customers.", {**_SELECTION, **_COUNT}),
    "order_summary": Tool(order_summary, "Orders by status (cancelled, returned), largest orders, best day and average "
                          "discount.", {**_SELECTION, **_COUNT}),
    "compare_regions": Tool(compare_regions, "Compare sales results between regions.", {**_SELECTION, **_METRIC}),
    "compare_categories": Tool(compare_categories, "Compare sales results between product categories.",
                               {**_SELECTION, **_METRIC}),
    "monthly_trend": Tool(monthly_trend, "Revenue, profit, orders and growth for each month.", _SELECTION),
    "yearly_results": Tool(yearly_results, "Revenue, profit and orders for each year.", _SELECTION),
    "get_low_stock": Tool(get_low_stock, "Products at or below their low-stock limit, most urgent first.",
                          {**_CATEGORIES, **_COUNT}),
    "get_inventory": Tool(get_inventory, "Units and value in stock, and how many products are low or out of stock.",
                          _CATEGORIES),
    "finance_summary": Tool(finance_summary, "Whole company: revenue, product cost, gross profit, estimated salaries "
                            "and result after salaries, per year.", _PERIOD),
    "staff_summary": Tool(staff_summary, "Human resources: number of employees, estimated yearly pay, average hourly "
                          "rate and leave, per department.", {}),
    "purchase_summary": Tool(purchase_summary, "Procurement: value of purchase orders, open orders, refused goods and "
                             "the biggest suppliers.", {**_PERIOD, **_COUNT}),
    "draft_purchase_orders": Tool(
        draft_purchase_orders, "Draft purchase orders for products that are low on stock: supplier, quantity and value.",
        {"plan_ahead_percent": {"type": "integer", "minimum": 0, "maximum": 100,
                                "description": "Also include products up to this percentage above their limit."}}),
    "get_recommendations": Tool(get_recommendations,
                                "Rule-based business recommendations with their calculated evidence.", {}),
    "define_term": Tool(define_term, "Look up how a business term is defined and calculated in this application.",
                        {"term": {"type": "string", "description": "The term to look up."}}),
}


def tool_schemas() -> list[dict]:
    """Return the approved functions in the OpenAI tool-calling format."""
    return [{"type": "function", "function": {
        "name": name, "description": tool.description,
        "parameters": {"type": "object", "properties": tool.parameters, "additionalProperties": False},
    }} for name, tool in TOOLS.items()]


def run_tool(data: BusinessData, name: str, arguments: dict) -> ToolResult:
    """Run one approved function after checking its name and parameters."""
    tool = TOOLS.get(name)
    if tool is None:
        raise QueryError(f"{name!r} is not an approved function.")
    if not isinstance(arguments, dict):
        raise QueryError("The parameters are not valid.")
    unknown = set(arguments) - set(tool.parameters)
    if unknown:
        raise QueryError(f"Unknown parameters: {', '.join(sorted(unknown))}.")
    return tool.run(data, arguments)


# --------------------------------------------- question understanding (rules)

NUMBER_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
                "nine": 9, "ten": 10, "fifteen": 15, "twenty": 20}
MONTHS = {name: index for index, name in enumerate(
    "january february march april may june july august september october november december".split(), start=1)}

_CHANGE_REQUEST = re.compile(
    r"\b(delete|truncate|erase|wipe|alter|insert|overwrite)\b.*"
    r"\b(orders?|data|database|tables?|records?|rows?|customers?|products?|sales|stock|everything|into)\b"
    # "Explain the drop in sales" is a normal question, "drop the orders" is not.
    r"|\bdrop\s+(?:(?:the|all|my|our|every)\s+)*"
    r"(?:tables?|databases?|orders?|data|records?|rows?|customers?|products?|sales|stock|everything)\b"
    r"|\bselect\s+\*|\bselect\b.+\bfrom\s+(?:orders|order_items|products|customers|import_log|sqlite_\w+)\b"
    r"|\bupdate\b.+\bset\b|;\s*--", re.IGNORECASE | re.DOTALL)


def is_change_request(question: str) -> bool:
    """True when the text asks to change data or contains SQL."""
    return bool(_CHANGE_REQUEST.search(question))


_UNSUPPORTED_PERIOD = re.compile(
    r"\b(today|yesterday|tomorrow|weeks?|weekly|daily|\d+ days|next (?:month|quarter|year)|forecast\w*|predict\w*)\b")


def _dates(start: pd.Timestamp, end: pd.Timestamp) -> dict:
    return {"start_date": f"{start:%Y-%m-%d}", "end_date": f"{end:%Y-%m-%d}"}


def _find_period(text: str, last_day: pd.Timestamp) -> dict:
    """Read periods such as 'last month', 'Q1 2024', 'March' or 'from 2023 to 2024'.

    Two periods in one question give the range that covers both. A month or quarter
    without a year means the most recent one in the data.
    """
    if _UNSUPPORTED_PERIOD.search(text):
        raise QueryError("This question needs a day, a week or a forecast. Demo mode can only answer for months, "
                         "quarters and years that are in the data.")
    match = re.search(r"\b(?:last|past|previous|latest)\s+(\d+|[a-z]+)\s+months?\b", text)
    if match:
        count = int(match.group(1)) if match.group(1).isdigit() else NUMBER_WORDS.get(match.group(1))
        if count:
            return {"period": f"last_{count}_months"}
    named = [unit for unit in ("month", "quarter", "year")
             for pattern in (rf"\b(?:this|current|latest) {unit}\b", rf"\b(?:last|previous) {unit}\b")
             if re.search(pattern, text)]
    if named == ["month", "month"]:
        return {"period": "last_2_months"}
    if named == ["year", "year"]:
        return _dates(pd.Timestamp(last_day.year - 1, 1, 1), last_day)
    for unit in named[:1]:
        this = re.search(rf"\b(?:this|current|latest) {unit}\b", text)
        return {"period": f"{'this' if this else 'last'}_{unit}"}

    found = []  # (start, end) of each period in the question
    years = [int(year) for year in re.findall(r"\b(?:20|19)\d{2}\b", text)]
    months = [(place.start(), index, 1) for name, index in MONTHS.items()
              for place in re.finditer(rf"\b{name}\b" if name != "may" else r"(?<=\b(?:in|of|to) )may\b|\bmay (?=\d{4})", text)]
    if years:  # short names such as 'mar' are only safe next to a year
        months += [(place.start(), index, 1) for name, index in MONTHS.items() if name != "may"
                   for place in re.finditer(rf"\b{name[:3]}\b", text)]
    quarters = [(place.start(), int(place.group(1)) * 3 - 2, 3) for place in re.finditer(r"\bq([1-4])\b", text)]
    for position, month, length in sorted(months + quarters):
        after = re.search(r"\b((?:20|19)\d{2})\b", text[position:])
        year = int(after.group(1)) if after else years[-1] if years else last_day.year
        start = pd.Timestamp(year, month, 1)
        if not years and start > last_day:
            start -= pd.DateOffset(years=1)
        found.append((start, start + pd.DateOffset(months=length) - pd.Timedelta(days=1)))
    if not found:
        found = [(pd.Timestamp(year, 1, 1), pd.Timestamp(year, 12, 31)) for year in years]
    if not found:
        return {}
    start, end = min(period[0] for period in found), max(period[1] for period in found)
    if re.search(r"\bsince\b", text):
        end = max(end, last_day)
    return _dates(start, end)


def _find_product(text: str, data: BusinessData) -> str | None:
    """Return the longest product name, with or without its size, that the question contains."""
    names = {name.lower() for name in data.products["product_name"]}
    names |= {name.rsplit(",", 1)[0] for name in names if "," in name}
    present = [name for name in names if name in text and re.search(rf"(?<!\w){re.escape(name)}(?!\w)", text)]
    return max(present, key=len, default=None)


def _mentioned(text: str, names: list[str]) -> list[str]:
    """Return the names from the data that appear in the question (singular or plural)."""
    found = []
    for name in names:
        stem = re.escape(name.lower().removesuffix("s"))
        if name != "Unknown" and re.search(rf"\b{stem}s?\b", text):
            found.append(name)
    return found


def understand_question(question: str, data: BusinessData) -> tuple[str, dict] | None:
    """Classify the intent with keyword rules and return (function, parameters).

    Used in demo mode. Returns None when no rule fits, so the caller can say so
    instead of guessing.
    """
    text = question.lower()

    def has(pattern: str) -> bool:
        return re.search(pattern, text) is not None

    if has(r"\b(mean|means|meaning|define|definition|stands? for)\b|\bhow (is|are|do you|does)\b.*\bcalculat") \
            and search_glossary(question):
        return "define_term", {"term": question}

    product = _find_product(text, data)
    # Words inside a product name, such as 'Bike' in 'Hitch Rack - 4-Bike', are not categories.
    text = text.replace(product, " ") if product else text
    selection = _find_period(text, data.last_day)
    # Countries without sales are recognised too. Otherwise the answer would be the total of all regions.
    regions = _mentioned(text, sorted({*data.regions, *ARAB_COUNTRIES}))
    categories = _mentioned(text, data.categories)
    if regions:
        selection["regions"] = regions
    if categories:
        selection["categories"] = categories
    only_category = {"categories": categories} if categories else {}

    if has(r"\bmargins?\b"):
        metric = "margin"
    elif has(r"\bprofit"):
        metric = "profit"
    elif has(r"\brevenue\b|\bsales\b|\bturnover\b"):
        metric = "revenue"
    elif has(r"\bselling\b|\bsold\b|\bsell(s|ers?)?\b|\bunits?\b|\bquantity\b|\bpopular\b"):
        metric = "units"
    elif has(r"\borders?\b|\bordered\b"):
        metric = "orders"
    else:
        metric = "revenue"
    worst = has(r"\b(worst|lowest|least|bottom|weakest|poorest|lowest-performing|underperforming)\b")
    count_match = re.search(r"\b(?:top|best|bottom|worst|first|lowest|highest)\s+(\d+|[a-z]+)\b", text)
    count = None
    if count_match:
        word = count_match.group(1)
        count = int(word) if word.isdigit() else NUMBER_WORDS.get(word)
    counted = {"count": count} if count else {}

    period = {key: value for key, value in selection.items() if key in _PERIOD}
    if has(r"\bdraft\b|\b(should|must|need to|have to) (we |i )?(buy|re-?order|order)\b|\bto (buy|order) (now|next)\b"):
        ahead = re.search(r"\b(\d{1,3}) ?(%|percent)", text)
        return "draft_purchase_orders", {"plan_ahead_percent": int(ahead.group(1))} if ahead else {}
    if has(r"\b(recommend\w*|advice|advise|suggest\w*|improve\w*|should (we|i)|what can we do|action plan)\b"):
        return "get_recommendations", {}
    lowest = worst or has(r"\b(cheap(est)?|smallest|minimum|fewest)\b")
    extreme = lowest or has(r"\b(most|highest|biggest|largest|maximum|greatest|top|expensive|best)\b")
    listing = {**only_category, **counted, "order": "lowest" if lowest else "highest"}
    if product:
        return "product_details", {**selection, "product": product}
    if has(r"\b(customers?|clients?|buyers?)\b"):
        return "customer_summary", {**selection, **counted}
    if has(r"\bdifference between\b.*\bprices?\b.*\bcosts?\b|\bprices? minus\b"):
        return "list_products", {**listing, "by": "price_minus_cost"}
    if has(r"\b(prices?|priced|expensive|cheap(est)?)\b") and not has(r"\b(suppliers?|vendors?|purchas\w*|buy|bought)\b"):
        return "list_products", {**listing, "by": "price"}
    if has(r"\bproducts?\b|\bitems?\b"):
        if has(r"\bcosts?\b") and extreme:
            return "list_products", {**listing, "by": "cost"}
        if has(r"\b(most|highest|biggest|largest|least|lowest|fewest)\b.*\b(stock|inventory)\b"):
            return "list_products", {**listing, "by": "stock"}
        if has(r"\bnever\b|\bnot (been )?sold\b|\bunsold\b") or (categories and has(r"\b(list|which|what|show)\b") and not (
                extreme or has(r"\b(sales|sell\w*|sold|revenue|profits?|margins?|stock)\b"))):
            return "list_products", listing
        if has(r"\bat a loss\b|\blos(e|es|ing|t) (us )?money\b|\bunprofitable\b"):
            return "rank_products", {**selection, **counted, "metric": "profit", "order": "worst"}
    if has(r"\bdiscounts?\b|\b(which|what|best|worst) day\b|\border status\w*\b"
           r"|\b(largest|biggest|highest) (single )?orders?\b|\b(cancel\w*|returned|rejected|refunded)\b"):
        return "order_summary", {**selection, **counted}
    if has(r"\blow[- ]?(on |in )?stock\b|\bre-?(order|stock)\w*\b|\bout of stock\b|\brunning (out|low)\b|\bshortages?\b"):
        return "get_low_stock", {**only_category, **counted}
    if has(r"\bstock\b|\binventory\b|\bwarehouse\b|\bhow many (different )?products (do|are|have)\b"):
        return "get_inventory", only_category
    if has(r"\b(employees?|staff|workers?|headcount|payroll|salar(y|ies)|wages?|departments?|human resources|hr|"
           r"vacation|sick leave|hourly)\b|\bwho works?\b") and not has(r"\bafter salaries\b"):
        return "staff_summary", {}
    sold = has(r"\brevenue\b|\bsales\b|\bprofits?\b|\bmargins?\b|\bsold\b|\bselling\b")
    if sold and has(r"\b(suppliers?|vendors?)\b"):
        return None  # there is no approved calculation of sales per supplier
    if has(r"\b(suppliers?|vendors?|purchas\w*|procurement|spend(ing)?|spent|buy|bought)\b"):
        return "purchase_summary", {**period, **counted}
    if has(r"\bfinanc\w*|\bafter salaries\b|\bincome statement\b|\bnet (profit|result|income)\b|\bgross profit\b"
           r"|\bcosts?\b|\bexpenses?\b") and not regions and not categories:
        return "finance_summary", period
    if has(r"\bproducts?\b|\bitems?\b|\bbest[- ]?sell\w*\b|\btop[- ]?sell\w*\b") \
            and not has(r"\bcategor(y|ies)\b"):
        single = has(r"\bwhich product\b|\bwhat product\b|\bthe (best|worst|top) (selling )?product\b")
        return "rank_products", {**selection, "metric": metric, "order": "worst" if worst else "best",
                                 **(counted or ({"count": 3} if single else {"count": 5}))}
    if has(r"\bregions?\b|\bregional\b|\bterritor(y|ies)\b|\bcountr(y|ies)\b") or len(regions) > 1:
        return "compare_regions", {**selection, "metric": metric}
    if has(r"\bcategor(y|ies)\b") or len(categories) > 1:
        return "compare_categories", {**selection, "metric": metric}
    if has(r"\b(which|what|best|worst) year\b|\byear (had|has|was|is)\b") or (
            re.search(r"\bcompare\b|\bversus\b|\bvs\b", text) and (
            len(set(re.findall(r"\b(?:20|19)\d{2}\b", text))) > 1 or has(r"\bthis year\b.*\blast year\b|\blast year\b.*\bthis year\b"))):
        return "yearly_results", selection
    if has(r"\b(which|what|worst) month\b|\bmonth (had|has|was|is)\b") or selection.get("period") == "last_2_months":
        return "monthly_trend", selection
    if has(r"\b(yearly|annual|annually|by year|per year|each year|every year|year over year)\b"):
        return "yearly_results", selection
    if has(r"\btrends?\b|\bmonthly\b|\bover time\b|\bper month\b|\bby month\b|\beach month\b|\bbest month\b|\bseason\w*\b") \
            and not has(r"\bgrowth\b"):
        return "monthly_trend", selection
    for pattern, focus in (
        (r"\bmargins?\b", "margin"), (r"\baverage order\b|\baov\b|\border value\b", "average_order_value"),
        (r"\bgrowth\b|\bgrow(n|ing)?\b", "growth"), (r"\bprofits?\b|\bearn(ed|ings)?\b", "profit"),
        (r"\brevenue\b|\bsales\b|\bturnover\b", "revenue"), (r"\borders?\b", "orders"),
        (r"\bunits?\b|\bsold\b", "units"),
        (r"\bkpis?\b|\bperformance\b|\bsummar(y|ise|ize)\b|\boverview\b|\bkey figures\b", None),
    ):
        if has(pattern):
            return "get_kpis", {**selection, **({"focus": focus} if focus else {})}
    return None
