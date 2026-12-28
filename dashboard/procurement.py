"""Page 6: purchases, suppliers and automatic drafts of purchase orders."""

import streamlit as st

from dashboard.common import kpi_cards, load_data_or_stop, page_header, show_chart, show_table, stop_without
from src import eda, procurement
from src.formatting import compact_money, day, money, number, percent
from src.report_generator import table_to_csv


def render() -> None:
    page_header("Procurement", "What the company buys, from whom, and what to order next.",
                "Procurement means buying from suppliers.\n\nThe app prepares orders for products that are running out. "
                "Move the slider to plan further ahead. Then download the list, check it, and send it yourself.")
    data = load_data_or_stop()
    stop_without(data.purchases, "purchase orders")
    summary, suppliers, symbol = (
        procurement.purchase_summary(data.purchases), procurement.by_supplier(data.purchases), data.currency)
    kpi_cards([
        ("Purchase orders", number(summary["orders"]), None, "Rejected orders are not counted."),
        ("Value of purchases", compact_money(summary["spending"], symbol), None, None),
        ("Suppliers", number(summary["suppliers"]), None, None),
        ("Open orders", number(summary["open_orders"]), None, "Pending or approved, not complete yet."),
        ("Refused goods", percent(summary["returned_share"]), None, "Share of the received units that were refused."),
    ])
    dates = data.purchases["order_date"]
    st.caption(f"All purchase orders from {day(dates.min())} to {day(dates.max())}.")

    st.subheader("Draft the next purchase orders")
    st.markdown("The application finds products that are low on stock, checks whether a delivery is still on its way, and "
                "fills in the supplier, the usual quantity and the last price. **Nothing is sent.** A person decides.")
    ahead = st.slider("Plan ahead: also include products up to this much above their low-stock limit", 0, 100, 0, 10,
                      format="%d%%")
    plan = procurement.reorder_plan(data.levels, data.purchases, ahead)
    ready = plan[plan["next_step"] == procurement.ORDER_NOW]
    if plan.empty:
        st.success("No product is low on stock.", icon=":material/check_circle:")
    else:
        waiting = int((plan["next_step"] == procurement.ALREADY_ORDERED).sum())
        st.info(f"{len(plan)} products checked: {len(ready)} to order now "
                f"({money(ready['order_value'].sum(), symbol).replace('$', chr(92) + '$')}), "
                f"{waiting} waiting for delivery, {len(plan) - len(ready) - waiting} without a known supplier.",
                icon=":material/fact_check:")
        show_table(plan, symbol)
    if len(ready):
        st.download_button("Download the drafts (CSV)", table_to_csv(ready), "draft_purchase_orders.csv", "text/csv")

    show_chart(eda.monthly_spending(procurement.spending_by_month(data.purchases), symbol), "spending_months")
    show_chart(eda.ranked_bars(suppliers.head(10), "supplier", "spending", "The 10 biggest suppliers", symbol),
               "suppliers")
    st.subheader("All suppliers")
    show_table(suppliers, symbol, height=420)
