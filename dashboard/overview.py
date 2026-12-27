"""Page 1: business performance at a glance."""

import streamlit as st

from dashboard.common import kpi_cards, load_data_or_stop, page_header, show_chart, show_table, sidebar_filters
from src import analytics, business_intelligence as bi, eda
from src.formatting import compact_money, money, month_name, number, percent


def render() -> None:
    page_header("Overview", "Revenue, profit, orders and the latest transactions.")
    data = load_data_or_stop()
    sales, _ = sidebar_filters(data)
    kpis, symbol = bi.sales_kpis(sales), data.currency

    kpi_cards([
        ("Total revenue", compact_money(kpis.total_revenue, symbol), None, money(kpis.total_revenue, symbol, 2)),
        ("Total profit", compact_money(kpis.total_profit, symbol), None, "Revenue minus product cost."),
        ("Profit margin", percent(kpis.profit_margin), None, "Profit as a share of revenue."),
        ("Orders", number(kpis.total_orders), None, "Cancelled, rejected and returned orders are not counted."),
        ("Average order value", compact_money(kpis.average_order_value, symbol), None, "Revenue divided by orders."),
    ])
    if kpis.monthly_growth is not None:
        direction = "rose" if kpis.monthly_growth >= 0 else "fell"
        st.caption(f"In {month_name(kpis.latest_month)}, the latest month shown, revenue was "
                   f"{money(kpis.latest_month_revenue, symbol).replace('$', chr(92) + '$')}. It {direction} by "
                   f"{percent(abs(kpis.monthly_growth))} compared with the month before.")

    months = analytics.by_month(sales)
    show_chart(eda.sales_trend(months, symbol), "overview_trend")
    left, right = st.columns(2)
    with left:
        show_chart(eda.ranked_bars(analytics.by_category(sales), "product_category", "revenue",
                                   "Revenue by category", symbol), "overview_category")
    with right:
        show_chart(eda.ranked_bars(analytics.rank_products(sales, "revenue", 5), "product_name", "revenue",
                                   "Top 5 products by revenue", symbol), "overview_products")
    st.subheader("Recent transactions")
    show_table(analytics.recent_orders(sales), symbol)
