"""Page 3: stock levels and low-stock alerts."""

import streamlit as st

from dashboard.common import get_settings, kpi_cards, load_data_or_stop, page_header, show_chart, show_table
from src import business_intelligence as bi, eda
from src.formatting import compact_money, number
from src.report_generator import table_to_csv


def render() -> None:
    page_header("Inventory Management", "What is in the warehouse, and what is running out.",
                "A product is **low** when its stock is at or below its limit. You can change this rule on the left.\n\n"
                "To correct the stock or limit of one product, open the Add and Edit page.")
    data, settings = load_data_or_stop(), get_settings()
    with st.sidebar:
        st.subheader("Low-stock rule")
        method = st.radio("Limit", ["reorder_point", "threshold"],
                          index=["reorder_point", "threshold"].index(settings.low_stock_method),
                          format_func={"reorder_point": "Each product's own limit",
                                       "threshold": "Same limit for all products"}.get)
        threshold = st.number_input("General limit (units)", 0, 100_000, settings.low_stock_threshold, step=10,
                                    help="Also used for products that have no limit of their own.")
        st.caption("This changes the page only. The assistant and the reports use the values in the .env file.")
    levels = bi.stock_levels(data.products, method, int(threshold))
    summary, low = bi.inventory_summary(levels), bi.low_stock_products(levels)

    kpi_cards([
        ("Products", number(summary["products"]), None, None),
        ("Units in stock", number(summary["units_in_stock"]), None, None),
        ("Stock value", compact_money(summary["stock_value"], data.currency), None,
         "Units in stock multiplied by the latest unit cost."),
        ("Out of stock", number(summary["out_of_stock"]), None, None),
        ("Low stock", number(summary["low_stock"]), None, "At or below the limit, but not empty."),
    ])
    st.subheader("Low-stock alerts")
    if low.empty:
        st.success("No product is at or below its limit.", icon=":material/check_circle:")
    else:
        st.warning(f"{len(low)} products are at or below their limit.", icon=":material/warning:")
        columns = ["product_id", "product_name", "product_category", "supplier", "stock_quantity",
                   "low_stock_limit", "shortage", "stock_status"]
        show_table(low[columns], data.currency)
        st.download_button("Download alerts (CSV)", table_to_csv(low[columns]), "low_stock.csv", "text/csv")
    if summary["no_record"]:
        st.info(f"{summary['no_record']} products have no stock record, so they cannot be checked.",
                icon=":material/info:")
    left, right = st.columns(2)
    with left:
        show_chart(eda.stock_status_bars(summary), "stock_status")
    with right:
        show_chart(eda.ranked_bars(bi.stock_by_category(levels), "product_category", "units",
                                   "Units in stock by category"), "stock_category")
    show_chart(eda.stock_histogram(levels), "stock_histogram")
    st.subheader("Product availability")
    search, status = st.columns([2, 1])
    text = search.text_input("Search by product name or ID")
    chosen = status.multiselect("Stock status", bi.STOCK_STATUSES, placeholder="All statuses")
    view = levels
    if text:
        view = view[view["product_name"].str.contains(text, case=False, regex=False)
                    | view["product_id"].str.contains(text, case=False, regex=False)]
    if chosen:
        view = view[view["stock_status"].isin(chosen)]
    show_table(view[["product_id", "product_name", "product_category", "supplier", "stock_quantity",
                     "low_stock_limit", "stock_status", "stock_value"]], data.currency, height=420)
