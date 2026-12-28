"""Page 8: create and export business reports."""

import pandas as pd
import streamlit as st

from dashboard.common import kpi_cards, load_data_or_stop, page_header, show_chart, show_table, sidebar_filters
from src import eda
from src.formatting import compact_money, number, percent
from src.report_generator import build_report, report_to_csv, report_to_pdf


def render() -> None:
    page_header("Reports", "Create a report for the period and regions chosen in the sidebar, then export it.",
                "1. Choose a period, region or category on the left.\n2. Click **Create PDF report**.\n3. Click "
                "**Download PDF**.\n\nThe CSV file opens in Excel.")
    data = load_data_or_stop()
    sales, selection = sidebar_filters(data)
    report = build_report(sales, data, selection)
    kpis, symbol = report.kpis, report.currency

    # The PDF is slower to make, so it is created only on request and kept until the selection changes.
    signature = (st.session_state.get("filter_version"), report.period, selection)
    left, right, _ = st.columns([1, 1, 2])
    if left.button("Create PDF report", type="primary", width="stretch"):
        with st.spinner("Creating the PDF..."):
            st.session_state["report_pdf"] = (signature, report_to_pdf(report))
    right.download_button("Download CSV", report_to_csv(report), "business_report.csv", "text/csv", width="stretch")
    saved = st.session_state.get("report_pdf")
    if saved and saved[0] == signature:
        st.success("The PDF report is ready.", icon=":material/check_circle:")
        st.download_button("Download PDF", saved[1], "business_report.pdf", "application/pdf")

    st.subheader(report.title)
    st.caption(f"{report.period}. {selection}.")
    kpi_cards([
        ("Revenue", compact_money(kpis.total_revenue, symbol), None, None),
        ("Profit", compact_money(kpis.total_profit, symbol), None, None),
        ("Margin", percent(kpis.profit_margin), None, None),
        ("Orders", number(kpis.total_orders), None, None),
        ("Average order value", compact_money(kpis.average_order_value, symbol), None, None),
    ])
    show_chart(eda.sales_trend(report.months, symbol), "report_trend")
    results = ["revenue", "profit", "margin", "units", "orders"]
    st.markdown("**Top products by revenue**")
    show_table(report.top_products[["product_name", *results]], symbol)
    left, right = st.columns(2)
    with left:
        st.markdown("**Regions**")
        show_table(report.regions[["region", "revenue", "profit", "margin"]], symbol)
    with right:
        st.markdown("**Categories**")
        show_table(report.categories[["product_category", "revenue", "profit", "margin"]], symbol)
    st.markdown("**Finance, human resources and procurement (whole company, all data)**")
    st.dataframe(pd.DataFrame(report.company, columns=["Area", "Measure", "Value"]), hide_index=True, width="stretch")
    st.markdown("**Recommendations**")
    st.caption(f"Suggestions from fixed business rules, not calculated facts. Based on: {report.advice_scope}.")
    for item in report.recommendations:
        with st.container(border=True):
            st.markdown(f"**{item.title}** ({item.priority} priority)")
            st.text(f"Evidence: {item.evidence}")
            st.text(f"Suggested action: {item.action}")
