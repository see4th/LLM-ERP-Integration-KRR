"""Finance, human resources and procurement, compared with results worked out by hand."""

import pandas as pd
import pytest

from config.settings import EMPLOYEES_FILE, PURCHASES_FILE
from database.connection import create_read_engine, create_write_engine
from database.importer import import_company_records, import_transactions
from database.queries import load_employees, load_purchases
from src import finance, human_resources as hr, procurement
from src.company_records import read_employees, read_purchases
from src.query_engine import QueryError, run_tool, understand_question
from src.recommendations import build_recommendations


def test_finance_subtracts_only_salaries_outside_production(company):
    months = finance.finance_by_month(company.sales, company.employees)
    # The first sale is on 10 January, so 22 of 31 days count. The last is on 21 February: 21 of 28 days.
    assert months["gross_profit"].tolist() == [110, 0]
    assert months["other_salaries"].tolist() == pytest.approx([52 * 22 / 31, 52 * 21 / 28])
    totals = finance.finance_totals(months)
    assert totals["revenue"] == 640 and totals["product_cost"] == 530
    assert totals["result"] == pytest.approx(110 - 52 * 22 / 31 - 39)


def test_a_full_year_has_exactly_one_yearly_pay(company):
    days = pd.date_range("2024-01-01", "2024-12-31")
    sales = pd.concat([company.sales.head(1)] * len(days)).assign(order_date=days)
    years = finance.finance_by_year(finance.finance_by_month(sales, company.employees))
    assert years["other_salaries"].tolist() == pytest.approx([0.3 * 2080])


def test_staff_figures(company):
    summary = hr.staff_summary(company.employees, pd.Timestamp("2025-02-28"))
    assert summary["employees"] == 3 and summary["departments"] == 2
    assert summary["yearly_pay"] == pytest.approx(30.3 * 2080)
    assert summary["years_employed"] == pytest.approx((10 + 10 + 5) / 3, abs=0.01)
    first = hr.by_department(company.employees).iloc[0]
    assert (first["department"], first["employees"], first["hourly_rate"]) == ("Production", 2, 15)


def test_purchases_leave_out_rejected_orders(company):
    summary = procurement.purchase_summary(company.purchases)
    assert (summary["orders"], summary["spending"], summary["suppliers"]) == (3, 3500, 2)
    assert (summary["open_orders"], summary["rejected_orders"], summary["returned_share"]) == (1, 1, 10)
    assert procurement.by_supplier(company.purchases)["supplier"].tolist() == ["Oak Ltd", "Glow Inc"]
    assert procurement.spending_by_month(company.purchases)["spending"].tolist() == [500, 3000]


def test_delivered_goods_do_not_count_as_on_their_way(company):
    delivered = company.purchases.assign(received=company.purchases["quantity"])
    plan = procurement.reorder_plan(company.levels, delivered).set_index("product_id")
    assert plan.loc["P3", "next_step"] == procurement.ORDER_NOW and plan.loc["P3", "order_value"] == 1200


def test_drafts_never_order_twice(company):
    plan = procurement.reorder_plan(company.levels, company.purchases).set_index("product_id")
    assert plan.loc["P3", "next_step"] == procurement.ALREADY_ORDERED and pd.isna(plan.loc["P3", "order_quantity"])
    # Median of 10 and 30 is 20, more than the 15 needed to reach twice the limit. The last price is 60.
    assert plan.loc["P1", ["next_step", "supplier", "order_quantity", "order_value"]].tolist() == [
        procurement.ORDER_NOW, "Oak Ltd", 20, 1200]
    nothing_known = procurement.reorder_plan(company.levels, company.purchases.head(0))
    assert set(nothing_known["next_step"]) == {procurement.NO_SUPPLIER}
    assert len(procurement.reorder_plan(company.levels, company.purchases, 300)) == 3


@pytest.mark.parametrize("question, tool", [
    ("How many employees do we have?", "staff_summary"), ("What is the payroll?", "staff_summary"),
    ("Who are our biggest suppliers?", "purchase_summary"), ("How much did we spend in 2025?", "purchase_summary"),
    ("What is our result after salaries?", "finance_summary"), ("What are our costs this year?", "finance_summary"),
    ("Draft purchase orders for low stock", "draft_purchase_orders"),
    ("What should we order next?", "draft_purchase_orders"),
    ("Which products should be reordered?", "get_low_stock"), ("How many orders do we have?", "get_kpis"),
    ("What should we do to improve profit?", "get_recommendations"),
])
def test_questions_reach_the_new_areas(company, question, tool):
    assert understand_question(question, company)[0] == tool


@pytest.mark.parametrize("tool", ["staff_summary", "purchase_summary", "draft_purchase_orders"])
def test_missing_records_are_explained(data, tool):
    with pytest.raises(QueryError, match="The data has no"):
        run_tool(data, tool, {})


@pytest.mark.parametrize("value", [-1, 101, "many", True])
def test_wrong_planning_values_are_refused(company, value):
    with pytest.raises(QueryError):
        run_tool(company, "draft_purchase_orders", {"plan_ahead_percent": value})


def test_job_titles_and_employee_ids_are_not_sent_to_the_model(company):
    content = str(run_tool(company, "staff_summary", {}).for_model())
    assert "Welder" not in content and "E1" not in content


def test_new_recommendations(company):
    titles = [item.title for item in build_recommendations(
        company.sales, company.levels, "$", company.employees.assign(hourly_rate=500.0), company.purchases)]
    assert "Bring salaries and gross profit into balance" in titles
    assert "Talk to suppliers about refused goods" in titles


def test_records_survive_the_database_and_a_replace_removes_them(company, cleaned, database_url):
    writer, reader = create_write_engine(database_url), create_read_engine(database_url)
    import_company_records(writer, company.employees, company.purchases)
    import_company_records(writer, company.employees, company.purchases)
    assert load_employees(reader)["hourly_rate"].sum() == pytest.approx(30.3)
    assert load_purchases(reader)["total"].sum() == 3599
    import_transactions(writer, cleaned, "more.csv", "add")
    assert len(load_employees(reader)) == 3
    import_transactions(writer, cleaned, "other company.csv", "replace")
    assert load_employees(reader).empty and load_purchases(reader).empty
    writer.dispose()
    reader.dispose()


def test_included_files():
    employees, purchases = read_employees(EMPLOYEES_FILE), read_purchases(PURCHASES_FILE)
    assert len(employees) == 290 and employees["employee_id"].is_unique
    assert len(purchases) == 8845 and not purchases.duplicated(["purchase_id", "line_number"]).any()
    assert ((purchases["quantity"] * purchases["unit_price"] - purchases["total"]).abs() < 0.01).all()
