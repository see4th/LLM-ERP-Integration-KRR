"""Page 4: what is left after product costs and salaries."""

import streamlit as st

from dashboard.common import kpi_cards, load_data_or_stop, page_header, show_chart, show_table
from src import eda, finance
from src.formatting import compact_money


def render() -> None:
    page_header("Finance", "What is left of the revenue after product costs and salaries, for the whole company.",
                "Start with the revenue. Take away what the products cost: that leaves the **gross profit**. Take away the "
                "salaries: that leaves the **result**.\n\nBelow zero means that the company lost money.\n\n"
                "Salaries are an estimate, because the data has only hourly rates.")
    data = load_data_or_stop()
    months = finance.finance_by_month(data.sales, data.employees)
    if months.empty:
        st.info("There are no counted sales, so there is nothing to calculate.", icon=":material/info:")
        st.stop()
    totals, years, symbol = finance.finance_totals(months), finance.finance_by_year(months), data.currency
    kpi_cards([
        ("Revenue", compact_money(totals["revenue"], symbol), None, None),
        ("Product cost", compact_money(totals["product_cost"], symbol), None, "What the sold products cost."),
        ("Gross profit", compact_money(totals["gross_profit"], symbol), None, "Revenue minus product cost."),
        ("Salaries (estimate)", compact_money(totals["other_salaries"], symbol), None,
         "Hourly rate x 2,080 hours a year, for all staff outside production."),
        ("Result (estimate)", compact_money(totals["result"], symbol), None, "Gross profit minus these salaries."),
    ])
    st.caption("Production wages and purchases are not subtracted, because the calculation assumes that they are part of "
               "the product cost. Rent, tax and other costs are not in the data.")
    if data.employees.empty:
        st.info("There are no staff records for the current data, so salaries are unknown.", icon=":material/info:")
    show_chart(eda.finance_trend(months, symbol), "finance_trend")
    show_chart(eda.finance_years(years, symbol), "finance_years")
    st.subheader("Results by year")
    show_table(years, symbol)
    st.caption(f"The data covers {data.first_day:%Y-%m-%d} to {data.last_day:%Y-%m-%d}, so the first and last years "
               "can be incomplete.")
