"""Page 5: staff, pay and leave per department."""

import streamlit as st

from dashboard.common import kpi_cards, load_data_or_stop, page_header, show_chart, show_table, stop_without
from src import eda, human_resources as hr
from src.formatting import compact_money, money, number


def render() -> None:
    page_header("Human Resources", "Staff, pay and leave per department.",
                "See where people work and what each department costs.\n\n"
                "Yearly pay is an estimate: hourly rate x 2,080 hours, which is 40 hours for 52 weeks.")
    data = load_data_or_stop()
    stop_without(data.employees, "staff records")
    summary, departments, symbol = (
        hr.staff_summary(data.employees, data.last_day), hr.by_department(data.employees), data.currency)
    kpi_cards([
        ("Employees", number(summary["employees"]), None, None),
        ("Departments", number(summary["departments"]), None, None),
        ("Yearly pay (estimate)", compact_money(summary["yearly_pay"], symbol), None, "Hourly rate x 2,080 hours."),
        ("Average hourly rate", money(summary["hourly_rate"], symbol, 2), None, None),
        ("Years employed", f"{summary['years_employed']:.1f}", None, "Average time from the hire date to the last sale."),
    ])
    left, right = st.columns(2)
    with left:
        show_chart(eda.ranked_bars(departments, "department", "employees", "Employees by department"), "staff_count")
    with right:
        show_chart(eda.ranked_bars(departments.sort_values("yearly_pay", ascending=False), "department", "yearly_pay",
                                   "Yearly pay by department (estimate)", symbol), "staff_pay")
    st.subheader("Departments")
    show_table(departments, symbol)
    st.caption("The page shows departments only. The project stores no names, birth dates or addresses.")
