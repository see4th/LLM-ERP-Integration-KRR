"""Page 1: business performance at a glance."""

import streamlit as st

from dashboard.common import (
    kpi_cards, load_data_or_stop, page_header, page_links, show_chart, show_table, sidebar_filters,
)
from src import analytics, business_intelligence as bi, eda
from src.formatting import compact_money, money, month_name, number, percent
from src.recommendations import build_recommendations

ATTENTION_ITEMS = 3


def render() -> None:
    page_header("Overview", "How your business is doing, on one page.",
                "**Revenue** is all the money from sales. **Profit** is what is left after paying for the products. "
                "**Margin** is the profit from every 100 of sales.\n\n"
                "Use the filters on the left to look at one period, region or category.\n\n"
                "Move the mouse over a chart to see the exact numbers.")
    data = load_data_or_stop()
    sales, _ = sidebar_filters(data)
    page_links([("assistant", "Ask a question"), ("edit", "Add an order, customer or product"),
                ("procurement", "See what to order"), ("reports", "Make a report")])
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

    advice = build_recommendations(data.sales, data.levels, symbol, data.employees, data.purchases)[:ATTENTION_ITEMS]
    if advice:
        with st.container(border=True):
            st.markdown("**Needs your attention** :gray[(whole company)]")
            for item in advice:
                st.markdown(f":material/arrow_right: **{item.title}**")
                st.text(item.evidence)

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
