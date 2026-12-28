"""Page 2: detailed sales analysis."""

import streamlit as st

from dashboard.common import kpi_cards, load_data_or_stop, page_header, show_chart, show_table, sidebar_filters
from src import analytics, business_intelligence as bi, eda
from src.analytics import METRICS
from src.formatting import compact_money, number, percent


def render() -> None:
    page_header("Sales Analytics", "Compare sales over time, by product, by category and by region.",
                "Click the tabs to switch between time, products, regions and orders.\n\n"
                "A place or product can sell a lot and still earn little. Look at the **margin** to see how much is left "
                "from every 100 of sales.")
    data = load_data_or_stop()
    sales, _ = sidebar_filters(data)
    kpis, symbol = bi.sales_kpis(sales), data.currency
    months = analytics.by_month(sales)
    kpi_cards([
        ("Revenue", compact_money(kpis.total_revenue, symbol), None, None),
        ("Orders", number(kpis.total_orders), None, None),
        ("Units sold", number(kpis.units_sold), None, None),
        ("Average order value", compact_money(kpis.average_order_value, symbol), None, None),
        ("Monthly growth", percent(kpis.monthly_growth, signed=True), None,
         "Revenue of the latest month shown, compared with the month before."),
    ])
    trends, products, regions, orders = st.tabs(["Trends", "Products", "Regions and categories", "Orders"])
    with trends:
        show_chart(eda.sales_trend(months, symbol), "sales_trend")
        left, right = st.columns(2)
        with left:
            show_chart(eda.yearly_bars(analytics.by_year(sales), symbol), "sales_years")
            st.caption("The first and last years can be incomplete.")
        with right:
            show_chart(eda.monthly_growth(months), "sales_growth")
        with st.expander("Monthly figures"):
            show_table(months, symbol)
    with products:
        controls = st.columns(3)
        metric = controls[0].selectbox("Rank by", list(METRICS), format_func=METRICS.get)
        order = controls[1].radio("Show", ["Best", "Lowest"], horizontal=True)
        count = controls[2].slider("Number of products", 5, 20, 10)
        ranking = analytics.rank_products(sales, metric, count, order == "Best")
        if ranking.empty:
            st.info("This ranking needs product costs, which this data does not have.")
        else:
            show_chart(eda.ranked_bars(ranking, "product_name", metric,
                                       f"{order} products by {METRICS[metric].lower()}", symbol), "sales_products")
        with st.expander("All products"):
            show_table(analytics.by_product(sales), symbol, height=400)
    with regions:
        for table, label, title in ((analytics.by_region(sales), "region", "region"),
                                    (analytics.by_category(sales), "product_category", "category")):
            left, right = st.columns(2)
            with left:
                show_chart(eda.ranked_bars(table, label, "revenue", f"Revenue by {title}", symbol), f"revenue_{title}")
            with right:
                show_chart(eda.margin_bars(table, label, f"Profit margin by {title}"), f"margin_{title}")
            with st.expander(f"Figures by {title}"):
                show_table(table, symbol)
    with orders:
        show_chart(eda.monthly_orders(months), "sales_orders")
        st.subheader("Orders by status")
        show_table(analytics.by_status(sales), symbol)
        st.subheader("Largest orders")
        largest = analytics.recent_orders(sales, len(sales)).nlargest(10, "revenue")
        show_table(largest, symbol)
