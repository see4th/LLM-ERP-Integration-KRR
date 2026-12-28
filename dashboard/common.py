"""Parts shared by all pages: data loading, filters, cards, charts and tables."""

from __future__ import annotations

from collections.abc import Callable

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from sqlalchemy import Engine
from sqlalchemy.exc import SQLAlchemyError

from config.settings import PROJECT_ROOT, RAW_DATA_FILE, Settings, load_settings
from database import queries
from database.connection import create_read_engine, create_write_engine
from scripts.setup_database import load_bundled_dataset
from src.analytics import SalesFilter, apply_filter
from src.query_engine import BusinessData

COLUMN_LABELS = {
    "product_id": "Product ID", "product_name": "Product", "product_category": "Category", "supplier": "Supplier",
    "region": "Region", "order_id": "Order", "order_date": "Date", "customer_id": "Customer",
    "order_status": "Status", "revenue": "Revenue", "profit": "Profit", "margin": "Margin", "units": "Units",
    "orders": "Orders", "month": "Month", "year": "Year", "growth": "Growth", "stock_quantity": "In stock",
    "low_stock_limit": "Low-stock limit", "shortage": "Below limit by", "stock_status": "Stock status",
    "stock_value": "Stock value", "unit_cost": "Unit cost", "reorder_point": "Reorder point",
    "products": "Products", "value": "Stock value", "quantity": "Quantity", "total_revenue": "Revenue",
    "department": "Department", "employees": "Employees", "hourly_rate": "Average hourly rate",
    "yearly_pay": "Yearly pay (estimate)", "vacation_hours": "Average vacation hours",
    "sick_leave_hours": "Average sick leave hours", "spending": "Purchases", "returned_share": "Refused goods",
    "on_order": "Still to arrive", "next_step": "Next step", "order_quantity": "Quantity to order",
    "unit_price": "Unit price", "order_value": "Order value", "product_cost": "Product cost",
    "gross_profit": "Gross profit", "other_salaries": "Salaries outside production (estimate)",
    "result": "Result after salaries (estimate)", "sale_price": "Selling price", "price_minus_cost": "Price minus cost",
    "customer_name": "Customer name", "average_discount": "Average discount",
}
MONEY = {"revenue", "profit", "stock_value", "unit_cost", "value", "total_revenue", "hourly_rate", "yearly_pay",
         "spending", "unit_price", "order_value", "product_cost", "gross_profit", "other_salaries", "result",
         "sale_price", "price_minus_cost"}
PERCENT = {"margin", "growth", "returned_share"}
FILTERS = ("start", "end", "regions", "categories")
WHOLE = {"units", "orders", "stock_quantity", "low_stock_limit", "shortage", "reorder_point", "products", "quantity",
         "employees", "vacation_hours", "sick_leave_hours", "on_order", "order_quantity"}


@st.cache_resource
def get_settings() -> Settings:
    return load_settings()


@st.cache_resource
def get_write_engine() -> Engine:
    """Engine for imports and edits. Creating it also creates missing tables."""
    return create_write_engine(get_settings().database_url)


@st.cache_resource
def get_read_engine() -> Engine:
    get_write_engine()
    return create_read_engine(get_settings().database_url)


@st.cache_resource(max_entries=2, show_spinner="Loading business data...")
def _load_business_data(version: int, database_url: str) -> BusinessData:
    """Load the data once per import or edit. All pages share it and must not change it."""
    settings, engine = get_settings(), get_read_engine()
    return BusinessData(queries.load_sales(engine), queries.load_products(engine), settings.low_stock_method,
                        settings.low_stock_threshold, settings.currency_symbol,
                        queries.load_employees(engine), queries.load_purchases(engine),
                        queries.load_customers(engine))


def load_data_or_stop() -> BusinessData:
    """Return the business data, or show what to do when there is none."""
    try:
        engine = get_read_engine()
        ready = queries.has_data(engine)
        if ready:
            return _load_business_data(queries.data_version(engine), get_settings().database_url)
    except (SQLAlchemyError, ValueError):
        st.error("The database could not be opened. Check DATABASE_URL in the .env file.", icon=":material/error:")
        st.stop()
    st.info("The database is empty. Load the included AdventureWorks sample data, "
            "or bring in your own data on the Data Management or Add and Edit page.", icon=":material/database:")
    if not RAW_DATA_FILE.exists():
        st.warning("The included dataset file is missing. Run: python scripts/build_dataset.py")
    elif st.button("Load the included sample data", type="primary"):
        with st.spinner("Cleaning and importing about 121,000 order lines..."):
            load_bundled_dataset(get_settings().database_url)
        st.rerun()
    st.stop()


def stop_without(records: pd.DataFrame, name: str) -> None:
    """Explain an area that has no records and stop the page."""
    if records.empty:
        st.info(f"There are no {name} for the current data. They come with the included sample data. To load it, "
                r"run: .venv\Scripts\python scripts\setup_database.py", icon=":material/info:")
        st.stop()


def plain(text: str) -> str:
    """Show text exactly as written: no Markdown, links, formulas or HTML from data or AI."""
    for character in "\\`*_{}[]()#+-.!|~<>$:":
        text = text.replace(character, "\\" + character)
    return text


def page_header(title: str, description: str, help_text: str = "") -> None:
    """Show the title, one sentence about the page, and a Help button with a plain explanation."""
    left, right = st.columns([6, 1], vertical_alignment="center")
    left.title(title)
    left.caption(description)
    if help_text:
        with right.popover("Help", icon=":material/help:", width="stretch"):
            st.markdown(help_text)


def page_links(links: list[tuple[str, str]]) -> None:
    """Show links to other pages in one row, as (page name, text)."""
    pages = st.session_state.get("pages")
    if pages:  # empty when a page runs on its own, as in the tests
        for column, (name, text) in zip(st.columns(len(links)), links):
            column.page_link(pages[name], label=text, icon=pages[name].icon, width="stretch")


def _clear_filters(first, last) -> None:
    st.session_state.update({"filter_start": first, "filter_end": last, "filter_regions": [], "filter_categories": []})


def apply_style() -> None:
    css = (PROJECT_ROOT / "assets" / "style.css").read_text(encoding="utf-8")
    st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)


def sidebar_filters(data: BusinessData) -> tuple[pd.DataFrame, str]:
    """Show the shared filters and return the matching sales and a description."""
    first, last = data.first_day.date(), data.last_day.date()
    version = queries.data_version(get_read_engine())
    if st.session_state.get("filter_version") != version:  # new data makes old choices invalid
        st.session_state.update({"filter_version": version, "saved_start": first, "saved_end": last,
                                 "saved_regions": [], "saved_categories": []})
        for name in FILTERS:
            st.session_state.pop(f"filter_{name}", None)
    saved = st.session_state
    # Streamlit forgets a control when another page is opened, so restore it from the saved copy.
    for name in FILTERS:
        if f"filter_{name}" not in saved:
            saved[f"filter_{name}"] = saved[f"saved_{name}"]
    with st.sidebar:
        st.subheader("Filters")
        start = st.date_input("From", min_value=first, max_value=last, key="filter_start")
        end = st.date_input("To", min_value=first, max_value=last, key="filter_end")
        regions = st.multiselect("Regions", data.regions, placeholder="All regions", key="filter_regions")
        categories = st.multiselect("Categories", data.categories, placeholder="All categories",
                                    key="filter_categories")
        st.button("Clear filters", icon=":material/filter_alt_off:", on_click=_clear_filters, args=(first, last),
                  disabled=(start, end, regions, categories) == (first, last, [], []), width="stretch")
    saved.update({"saved_start": start, "saved_end": end, "saved_regions": regions, "saved_categories": categories})
    if start > end:
        st.warning("The start date is after the end date.", icon=":material/warning:")
        st.stop()
    selected = apply_filter(data.sales, SalesFilter(
        pd.Timestamp(start), pd.Timestamp(end), tuple(regions), tuple(categories)))
    if selected.empty:
        st.warning("No sales match these filters. Choose a longer period or more regions.", icon=":material/search_off:")
        st.stop()
    description = f"{', '.join(regions) or 'All regions'}; {', '.join(categories) or 'all categories'}"
    return selected, description


def kpi_cards(cards: list[tuple[str, str, str | None, str | None]]) -> None:
    """Show cards of (label, value, change, help text) in one row."""
    for column, (label, value, change, help_text) in zip(st.columns(len(cards)), cards):
        column.metric(label, value, change, help=help_text)


def show_chart(figure: go.Figure, key: str) -> None:
    st.plotly_chart(figure, width="stretch", key=key, theme=None, config={"displaylogo": False})


def show_table(table: pd.DataFrame, symbol: str = "$", height: int | None = None) -> None:
    """Show a table with readable headers, separators, currency and percentages."""
    view = table.rename(columns=COLUMN_LABELS)
    formats: dict[str, Callable | str] = {}
    for column in table.columns:
        label = COLUMN_LABELS.get(column, column)
        if column in MONEY:
            formats[label] = lambda value: f"-{symbol}{-value:,.2f}" if value < 0 else f"{symbol}{value:,.2f}"
        elif column in PERCENT:
            formats[label] = "{:.1f}%"
        elif column in WHOLE:
            formats[label] = "{:,.0f}"
        elif column == "month":
            formats[label] = "{:%Y-%m}"
        elif column in ("order_date", "imported_at"):
            formats[label] = "{:%Y-%m-%d}"
    options = {"height": height} if height else {}
    st.dataframe(view.style.format(formats, na_rep="Unknown"), hide_index=True, width="stretch", **options)
