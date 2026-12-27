"""KPIs are checked against results worked out by hand for the shop in conftest.py."""

import pandas as pd
import pytest

from src import analytics, business_intelligence as bi
from src.analytics import SalesFilter, apply_filter
from src.recommendations import build_recommendations
from src.report_generator import build_report, report_to_csv, report_to_pdf, table_to_csv


def test_kpis(data):
    kpis = bi.sales_kpis(data.sales)
    assert kpis.total_revenue == 640  # 250 + 390, without the cancelled 500
    assert kpis.total_orders == 3
    assert kpis.average_order_value == pytest.approx(640 / 3)
    assert kpis.total_profit == 110
    assert kpis.profit_margin == pytest.approx(110 / 640 * 100)
    assert kpis.monthly_growth == pytest.approx(56.0)  # 250 -> 390
    assert kpis.units_sold == 5


def test_unknown_cost_gives_unknown_profit(data):
    kpis = bi.sales_kpis(data.sales.assign(cost=float("nan"), profit=float("nan")))
    assert kpis.total_profit is None and kpis.profit_margin is None and kpis.total_revenue == 640


def test_margin_uses_only_lines_with_a_cost(data):
    sales = data.sales.copy()
    sales.loc[sales["product_id"] == "P3", ["cost", "profit"]] = float("nan")
    kpis = bi.sales_kpis(sales)
    assert kpis.profit_margin == pytest.approx(140 / 340 * 100)
    assert kpis.cost_coverage == pytest.approx(340 / 640 * 100)


def test_groups(data):
    assert analytics.by_region(data.sales).set_index("region")["revenue"].to_dict() == {"North": 550, "South": 90}
    assert analytics.by_category(data.sales).set_index("product_category")["revenue"].to_dict() == {
        "Furniture": 590, "Lighting": 50}
    assert analytics.by_month(data.sales)["revenue"].tolist() == [250, 390]
    assert analytics.by_year(data.sales)["revenue"].tolist() == [640]


def test_months_without_sales_are_zero(data):
    sales = data.sales.copy()
    sales.loc[sales["order_date"] >= "2025-02-01", "order_date"] += pd.DateOffset(months=1)
    months = analytics.by_month(sales)
    assert months["revenue"].tolist() == [250, 0, 390]
    assert months["growth"].iloc[1] == -100 and pd.isna(months["growth"].iloc[2])


def test_ranking(data):
    assert analytics.rank_products(data.sales, "revenue", 1)["product_name"].tolist() == ["Sofa"]
    assert analytics.rank_products(data.sales, "units", 1)["product_name"].tolist() == ["Desk"]
    assert analytics.rank_products(data.sales, "profit", 1, best=False)["product_name"].tolist() == ["Sofa"]
    with pytest.raises(ValueError):
        analytics.rank_products(data.sales, "price")


def test_filter(data):
    limits = SalesFilter(pd.Timestamp("2025-02-01"), pd.Timestamp("2025-02-20"), ("North",), ("Furniture",))
    assert apply_filter(data.sales, limits)["order_id"].tolist() == ["3"]


def test_stock_rules(data):
    by_point = bi.stock_levels(data.products).set_index("product_name")["stock_status"].to_dict()
    assert by_point == {"Desk": bi.LOW, "Lamp": bi.HEALTHY, "Sofa": bi.OUT_OF_STOCK}
    by_limit = bi.stock_levels(data.products, "threshold", 50)
    assert bi.inventory_summary(by_limit)["low_stock"] == 2
    unknown = bi.stock_levels(data.products.assign(stock_quantity=float("nan")))
    assert bi.inventory_summary(unknown)["no_record"] == 3 and bi.low_stock_products(unknown).empty


def test_stock_is_not_multiplied_by_sales(data):
    assert bi.inventory_summary(data.levels)["units_in_stock"] == 45  # 5 + 40 + 0


def test_recommendations_are_based_on_the_data(data):
    advice = {item.title: item.evidence for item in build_recommendations(data.sales, data.levels)}
    assert "$30" in advice["Review products sold at a loss"] and "Sofa" in advice["Review products sold at a loss"]
    assert "2 of the 3" in advice["Restock best-selling products"]
    assert build_recommendations(data.sales.head(0), data.levels) == []


def test_reports(data):
    report = build_report(data.sales, data.sales, data.levels)
    pdf, table = report_to_pdf(report), report_to_csv(report).decode("utf-8-sig")
    assert pdf.startswith(b"%PDF") and len(pdf) > 10_000
    assert "KPI,Total revenue,amount,640.0" in table
    with pytest.raises(ValueError):
        build_report(data.sales.head(0), data.sales, data.levels)


def test_report_with_special_names_and_no_costs(data):
    sales = data.sales.assign(product_name="<b>Tête & \"x\"</i>", cost=float("nan"), profit=float("nan"))
    assert report_to_pdf(build_report(sales, sales, data.levels)).startswith(b"%PDF")


def test_csv_text_cannot_become_a_formula():
    assert b"'=1+1" in table_to_csv(pd.DataFrame({"name": ["=1+1"], "value": [-5]}))
    assert b",-5" in table_to_csv(pd.DataFrame({"name": ["=1+1"], "value": [-5]}))
