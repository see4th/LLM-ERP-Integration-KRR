"""Build business reports and export them to PDF and CSV."""

from __future__ import annotations

import io
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from xml.sax.saxutils import escape

import matplotlib
import pandas as pd
from matplotlib.figure import Figure
from matplotlib.ticker import FuncFormatter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from src import analytics, business_intelligence as bi, finance, human_resources as hr, procurement
from src.formatting import compact_money, day, money, month_name, number, percent
from src.query_engine import BusinessData
from src.recommendations import Recommendation, build_recommendations

BLUE, ORANGE, INK, QUIET, LINE = "#257de0", "#f47230", "#16202e", "#5b6675", "#d9dee5"
FONT, FONT_BOLD = "ReportSans", "ReportSans-Bold"


@dataclass
class BusinessReport:
    """All calculated content of one report."""

    title: str
    period: str
    selection: str
    created: datetime
    currency: str
    kpis: bi.SalesKpis
    months: pd.DataFrame
    top_products: pd.DataFrame
    worst_products: pd.DataFrame
    regions: pd.DataFrame
    categories: pd.DataFrame
    inventory: dict[str, float | int]
    low_stock: pd.DataFrame
    recommendations: list[Recommendation]
    advice_scope: str
    company: list[tuple[str, str, str]]  # (area, measure, value) of finance, staff and purchases


def company_rows(data: BusinessData) -> list[tuple[str, str, str]]:
    """Return the headline figures of finance, human resources and procurement for the whole company."""
    rows, symbol = [], data.currency
    totals = finance.finance_totals(finance.finance_by_month(data.sales, data.employees))
    rows += [("Finance", "Gross profit", money(totals["gross_profit"], symbol)),
             ("Finance", "Salaries outside production (estimate)", money(totals["other_salaries"], symbol)),
             ("Finance", "Result after salaries (estimate)", money(totals["result"], symbol))]
    if len(data.employees):
        staff = hr.staff_summary(data.employees, data.last_day)
        rows += [("Human resources", "Employees", number(staff["employees"])),
                 ("Human resources", "Yearly pay (estimate)", money(staff["yearly_pay"], symbol))]
    if len(data.purchases):
        bought = procurement.purchase_summary(data.purchases)
        suppliers = procurement.by_supplier(data.purchases)
        rows += [("Procurement", "Purchase orders", number(bought["orders"])),
                 ("Procurement", "Value of purchase orders", money(bought["spending"], symbol)),
                 ("Procurement", "Open purchase orders", number(bought["open_orders"]))]
        if len(suppliers):
            rows.append(("Procurement", "Biggest supplier", suppliers.iloc[0]["supplier"]))
    return rows


def build_report(sales: pd.DataFrame, data: BusinessData,
                 selection: str = "All regions and categories") -> BusinessReport:
    """Calculate a report for the selected sales.

    Finance, staff, purchases, inventory and recommendations always describe the whole
    company, because they are not stored per region.
    """
    levels, currency = data.levels, data.currency
    if sales.empty:
        raise ValueError("There are no sales in the selected period.")
    return BusinessReport(
        title="Business performance report",
        period=f"{day(sales['order_date'].min())} to {day(sales['order_date'].max())}",
        selection=selection, created=datetime.now(), currency=currency,
        kpis=bi.sales_kpis(sales), months=analytics.by_month(sales),
        top_products=analytics.rank_products(sales, "revenue", 10),
        worst_products=analytics.rank_products(sales, "revenue", 5, best=False),
        regions=analytics.by_region(sales), categories=analytics.by_category(sales),
        inventory=bi.inventory_summary(levels), low_stock=bi.low_stock_products(levels),
        recommendations=build_recommendations(data.sales, levels, currency, data.employees, data.purchases),
        advice_scope=f"All company data, 12 months until {day(data.last_day)}",
        company=company_rows(data),
    )


def kpi_rows(report: BusinessReport) -> list[tuple[str, str]]:
    """Return the KPI names and formatted values."""
    kpis, symbol = report.kpis, report.currency
    return [
        ("Total revenue", money(kpis.total_revenue, symbol)),
        ("Total orders", number(kpis.total_orders)),
        ("Average order value", money(kpis.average_order_value, symbol, 2)),
        ("Total profit", money(kpis.total_profit, symbol)),
        ("Profit margin", percent(kpis.profit_margin)),
        ("Units sold", number(kpis.units_sold)),
        (f"Growth in {month_name(kpis.latest_month)}", percent(kpis.monthly_growth, signed=True)),
    ]


# ------------------------------------------------------------------------ CSV

def _safe_text(value: object) -> object:
    """Stop spreadsheet programs from running text that looks like a formula."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


def table_to_csv(table: pd.DataFrame) -> bytes:
    """Return a table as CSV that Excel opens with the correct characters."""
    safe = table.copy()
    for column in safe.columns:
        if not pd.api.types.is_numeric_dtype(safe[column]) and not pd.api.types.is_datetime64_any_dtype(safe[column]):
            safe[column] = safe[column].map(_safe_text)
    return safe.to_csv(index=False).encode("utf-8-sig")


def report_to_csv(report: BusinessReport) -> bytes:
    """Return the report as one table: section, item, measure, value."""
    kpis = report.kpis
    rows: list[tuple[str, str, str, object]] = [
        ("Report", "Period", "text", report.period), ("Report", "Selection", "text", report.selection),
        ("KPI", "Total revenue", "amount", round(kpis.total_revenue, 2)),
        ("KPI", "Total orders", "count", kpis.total_orders),
        ("KPI", "Average order value", "amount", _round(kpis.average_order_value)),
        ("KPI", "Total profit", "amount", _round(kpis.total_profit)),
        ("KPI", "Profit margin", "percent", _round(kpis.profit_margin)),
        ("KPI", "Units sold", "count", kpis.units_sold),
        ("KPI", "Latest month growth", "percent", _round(kpis.monthly_growth)),
    ]
    rows += [(area, measure, "text", value) for area, measure, value in report.company]
    for section, table, label in (
        ("Month", report.months.assign(label=report.months["month"].dt.strftime("%Y-%m")), "label"),
        ("Region", report.regions, "region"), ("Category", report.categories, "product_category"),
        ("Top product", report.top_products, "product_name"),
        ("Lowest product", report.worst_products, "product_name"),
    ):
        for record in table.to_dict("records"):
            for measure in ("revenue", "profit", "units", "orders", "margin"):
                rows.append((section, record[label], measure, _round(record[measure])))
    for record in report.low_stock.to_dict("records"):
        rows.append(("Low stock", record["product_name"], "units in stock", record["stock_quantity"]))
        rows.append(("Low stock", record["product_name"], "limit", record["low_stock_limit"]))
    for item in report.recommendations:
        rows.append(("Recommendation", item.title, "evidence", item.evidence))
        rows.append(("Recommendation", item.title, "action", item.action))
    frame = pd.DataFrame(rows, columns=["Section", "Item", "Measure", "Value"])
    frame["Value"] = frame["Value"].astype(object)
    return table_to_csv(frame)


def _round(value: float | None) -> float | None:
    return None if value is None or pd.isna(value) else round(float(value), 2)


# ------------------------------------------------------------------------ PDF

def _register_fonts() -> None:
    """Use the DejaVu fonts that come with Matplotlib, so accents print correctly."""
    if FONT not in pdfmetrics.getRegisteredFontNames():
        folder = Path(matplotlib.get_data_path()) / "fonts" / "ttf"
        pdfmetrics.registerFont(TTFont(FONT, str(folder / "DejaVuSans.ttf")))
        pdfmetrics.registerFont(TTFont(FONT_BOLD, str(folder / "DejaVuSans-Bold.ttf")))


def _image(figure: Figure, width: float) -> Image:
    buffer = io.BytesIO()
    figure.savefig(buffer, format="png", dpi=180, bbox_inches="tight")
    buffer.seek(0)
    size = figure.get_size_inches()
    return Image(buffer, width=width, height=width * size[1] / size[0])


def _trend_chart(report: BusinessReport) -> Figure:
    figure = Figure(figsize=(8, 2.8))
    axis = figure.subplots()
    for column, color, label in (("revenue", BLUE, "Revenue"), ("profit", ORANGE, "Profit")):
        if report.months[column].notna().any():
            axis.plot(report.months["month"], report.months[column], color=color, linewidth=2, label=label,
                      marker="o" if len(report.months) == 1 else None)
    axis.yaxis.set_major_formatter(FuncFormatter(lambda value, _: compact_money(value, report.currency)))
    if axis.lines:
        axis.legend(frameon=False, loc="upper left", ncols=2, bbox_to_anchor=(0, 1.16), fontsize=9)
    axis.grid(axis="y", color=LINE, linewidth=0.8)
    axis.set_axisbelow(True)
    axis.spines[["top", "right", "left"]].set_visible(False)
    axis.tick_params(colors=QUIET, labelsize=8, length=0)
    return figure


def report_to_pdf(report: BusinessReport) -> bytes:
    """Return the report as a PDF document."""
    _register_fonts()
    body = ParagraphStyle("body", fontName=FONT, fontSize=9, leading=13, textColor=INK)
    quiet = ParagraphStyle("quiet", parent=body, fontSize=8, leading=11, textColor=QUIET)
    title = ParagraphStyle("title", parent=body, fontName=FONT_BOLD, fontSize=18, leading=24)
    heading = ParagraphStyle("heading", parent=body, fontName=FONT_BOLD, fontSize=12, leading=16,
                             spaceBefore=12, spaceAfter=6, keepWithNext=1)
    cell = ParagraphStyle("cell", parent=body, fontSize=8, leading=10)
    right = ParagraphStyle("right", parent=cell, alignment=2)
    symbol, buffer = report.currency, io.BytesIO()
    document = SimpleDocTemplate(buffer, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm,
                                 topMargin=16 * mm, bottomMargin=18 * mm, title=report.title,
                                 author="ERP Business Assistant")
    width = document.width

    def text(value: object, style: ParagraphStyle = body) -> Paragraph:
        return Paragraph(escape(str(value)), style)

    def table(headers: list[str], rows: list[list[str]], widths: list[float], text_columns: int = 1) -> Table:
        data = [[text(name, cell if index < text_columns else right) for index, name in enumerate(headers)]]
        data += [[text(value, cell if index < text_columns else right) for index, value in enumerate(row)]
                 for row in rows]
        result = Table(data, colWidths=[width * share for share in widths], repeatRows=1)
        result.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eef3fa")),
            ("LINEBELOW", (0, 0), (-1, -1), 0.5, colors.HexColor(LINE)),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]))
        return result

    def results(data: pd.DataFrame, label: str, header: str) -> Table:
        rows = [[row[label], money(row["revenue"], symbol), money(row["profit"], symbol), percent(row["margin"]),
                 number(row["orders"])] for row in data.to_dict("records")]
        return table([header, "Revenue", "Profit", "Margin", "Orders"], rows, [0.40, 0.18, 0.17, 0.12, 0.13])

    story: list = [
        text(report.title, title), text(f"Period: {report.period}. {report.selection}.", quiet),
        text(f"Created on {report.created:%Y-%m-%d %H:%M}. All figures are calculated from the imported ERP data.",
             quiet),
        text("Key figures", heading),
        table(["Measure", "Value"], [list(row) for row in kpi_rows(report)], [0.6, 0.4]),
        KeepTogether([text("Revenue and profit by month", heading), _image(_trend_chart(report), width)]),
        KeepTogether([text("Top products by revenue", heading),
                      results(report.top_products, "product_name", "Product")]),
        KeepTogether([text("Lowest products by revenue", heading),
                      results(report.worst_products, "product_name", "Product")]),
        KeepTogether([text("Categories", heading), results(report.categories, "product_category", "Category")]),
        text("Regions", heading), results(report.regions, "region", "Region"),
        KeepTogether([text("Finance, human resources and procurement (whole company, all data)", heading),
                      table(["Area", "Measure", "Value"], [list(row) for row in report.company], [0.25, 0.45, 0.3], 2),
                      text("Pay is an estimate. Production wages are assumed to be part of the product cost. Rent, tax and other "
                           "costs are not in the data.", quiet)]),
        text("Inventory (whole company, current stock)", heading),
        text(f"{number(report.inventory['units_in_stock'])} units in stock, worth "
             f"{money(report.inventory['stock_value'], symbol)} at the latest unit cost. "
             f"{report.inventory['out_of_stock']} products are out of stock, {report.inventory['low_stock']} are low "
             f"and {report.inventory['no_record']} have no stock record."),
        Spacer(1, 6),
    ]
    if len(report.low_stock):
        rows = [[row["product_name"], row["supplier"], number(row["stock_quantity"]), number(row["low_stock_limit"])]
                for row in report.low_stock.head(20).to_dict("records")]
        story.append(table(["Low-stock product", "Supplier", "In stock", "Limit"], rows, [0.42, 0.32, 0.13, 0.13], 2))
        if len(report.low_stock) > 20:
            story.append(text(f"Showing the 20 most urgent of {len(report.low_stock)} products.", quiet))
    # The heading travels with the first recommendation, so it is never alone at the end of a page.
    opening = [text("Recommendations", heading),
               text("Suggestions from fixed business rules, not calculated facts. "
                    f"Based on: {report.advice_scope}.", quiet)]
    for index, item in enumerate(report.recommendations):
        story.append(KeepTogether([
            *(opening if index == 0 else []), Spacer(1, 6),
            Paragraph(f'<font name="{FONT_BOLD}">{escape(item.title)}</font> ({escape(item.priority)} priority)', body),
            text(f"Evidence: {item.evidence}"), text(f"Suggested action: {item.action}")]))
    if not report.recommendations:
        story += [*opening, text("No rule found a problem in the current data.")]

    def footer(canvas, _document) -> None:
        canvas.saveState()
        canvas.setFont(FONT, 7.5)
        canvas.setFillColor(colors.HexColor(QUIET))
        canvas.drawString(18 * mm, 10 * mm, "ERP Business Assistant")
        canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, f"Page {canvas.getPageNumber()}")
        canvas.restoreState()

    document.build(story, onFirstPage=footer, onLaterPages=footer)
    return buffer.getvalue()
