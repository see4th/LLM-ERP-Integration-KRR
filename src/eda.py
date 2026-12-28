"""Interactive Plotly charts. They draw tables from analytics.py and never recalculate."""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go

from src.analytics import METRICS
from src.business_intelligence import HEALTHY, LOW, NO_RECORD, OUT_OF_STOCK
from src.formatting import compact_money

BLUE, ORANGE, RED = "#257de0", "#f47230", "#dc3c3d"
INK, QUIET, GRID, SURFACE = "#16202e", "#5b6675", "#e6e9ee", "#ffffff"
STATUS_COLORS = {OUT_OF_STOCK: RED, LOW: "#fbb315", HEALTHY: "#0aac23", NO_RECORD: "#9aa3af"}


def _style(figure: go.Figure, title: str, height: int = 340) -> go.Figure:
    """Apply the shared look: quiet grid, readable text and room for labels."""
    figure.update_layout(
        title={"text": title, "font": {"size": 15, "color": INK}, "x": 0, "xanchor": "left", "xref": "container",
               "pad": {"l": 16}},
        height=height, margin={"l": 16, "r": 28, "t": 72, "b": 16}, paper_bgcolor=SURFACE, plot_bgcolor=SURFACE,
        font={"color": QUIET, "size": 12}, hoverlabel={"bgcolor": SURFACE, "font": {"color": INK}},
        legend={"orientation": "h", "y": 1.02, "yanchor": "bottom", "x": 0}, bargap=0.35,
    )
    figure.update_xaxes(gridcolor=GRID, zerolinecolor=GRID, automargin=True, title=None)
    figure.update_yaxes(gridcolor=GRID, zerolinecolor=GRID, automargin=True, title=None)
    return figure


def _is_money(metric: str) -> bool:
    return metric in ("revenue", "profit", "value", "yearly_pay", "spending")


def sales_trend(months: pd.DataFrame, symbol: str = "$") -> go.Figure:
    """Revenue and profit per month."""
    figure = go.Figure()
    for column, color in (("revenue", BLUE), ("profit", ORANGE)):
        if months[column].notna().any():
            figure.add_scatter(
                x=months["month"], y=months[column], name=METRICS[column], mode="lines",
                line={"color": color, "width": 2}, hovertemplate=f"{symbol}%{{y:,.0f}}")
    figure.update_layout(hovermode="x unified")
    figure.update_xaxes(showgrid=False, hoverformat="%B %Y")
    figure.update_yaxes(tickprefix=symbol, tickformat="~s", rangemode="tozero")
    return _style(figure, "Revenue and profit by month")


def finance_trend(months: pd.DataFrame, symbol: str = "$") -> go.Figure:
    """Gross profit against salaries. Where the orange line is higher, the month made a loss."""
    figure = go.Figure()
    for column, color, name in (("gross_profit", BLUE, "Gross profit"),
                                ("other_salaries", ORANGE, "Salaries outside production (estimate)")):
        if months[column].notna().any():
            figure.add_scatter(x=months["month"], y=months[column], name=name, mode="lines",
                               line={"color": color, "width": 2}, hovertemplate=f"{symbol}%{{y:,.0f}}")
    figure.update_layout(hovermode="x unified")
    figure.update_xaxes(showgrid=False, hoverformat="%B %Y")
    figure.update_yaxes(tickprefix=symbol, tickformat="~s", rangemode="tozero")
    return _style(figure, "Gross profit and salaries by month")


def finance_years(years: pd.DataFrame, symbol: str = "$") -> go.Figure:
    """Gross profit and result per year."""
    figure = go.Figure()
    for column, color, name in (("gross_profit", BLUE, "Gross profit"),
                                ("result", ORANGE, "Result after salaries (estimate)")):
        if years[column].notna().any():
            figure.add_bar(x=years["year"].astype(str), y=years[column], name=name,
                           marker={"color": color, "cornerradius": 4},
                           text=[compact_money(value, symbol) for value in years[column]],
                           textposition="outside", cliponaxis=False, hovertemplate=f"%{{x}}: {symbol}%{{y:,.0f}}")
    figure.update_xaxes(showgrid=False, type="category")
    figure.update_yaxes(tickprefix=symbol, tickformat="~s")
    return _style(figure, "Gross profit and result by year")


def monthly_spending(months: pd.DataFrame, symbol: str = "$") -> go.Figure:
    """Value of the purchase orders per month."""
    figure = go.Figure(go.Bar(x=months["month"], y=months["spending"], marker={"color": BLUE, "cornerradius": 3},
                              hovertemplate=f"%{{x|%B %Y}}: {symbol}%{{y:,.0f}}<extra></extra>"))
    figure.update_xaxes(showgrid=False)
    figure.update_yaxes(tickprefix=symbol, tickformat="~s")
    return _style(figure, "Purchases by month")


def monthly_orders(months: pd.DataFrame) -> go.Figure:
    """Number of orders per month."""
    figure = go.Figure(go.Bar(x=months["month"], y=months["orders"], marker={"color": BLUE, "cornerradius": 3},
                              hovertemplate="%{x|%B %Y}: %{y:,.0f} orders<extra></extra>"))
    figure.update_xaxes(showgrid=False)
    return _style(figure, "Orders by month")


def monthly_growth(months: pd.DataFrame) -> go.Figure:
    """Revenue growth against the month before. Blue is growth and red is decline."""
    data = months.dropna(subset=["growth"])
    colors = [BLUE if value >= 0 else RED for value in data["growth"]]
    figure = go.Figure(go.Bar(x=data["month"], y=data["growth"], marker={"color": colors, "cornerradius": 3},
                              hovertemplate="%{x|%B %Y}: %{y:+.1f}%<extra></extra>"))
    # One extreme month, such as the first full month after a partial one, must not flatten the rest.
    if len(data) and data["growth"].max() > 200:
        figure.update_yaxes(range=[-105, 200])
        figure.add_annotation(text="Bars above 200% are cut off; hover to see the value", showarrow=False,
                              xref="paper", yref="paper", x=0, y=1.07, xanchor="left", font={"size": 11})
    figure.update_xaxes(showgrid=False)
    figure.update_yaxes(ticksuffix="%")
    return _style(figure, "Monthly sales growth")


def ranked_bars(table: pd.DataFrame, label: str, metric: str, title: str, symbol: str = "$") -> go.Figure:
    """Horizontal bars, in the order of the table, with the value at the end of each bar."""
    data = table.dropna(subset=[metric]).iloc[::-1]
    prefix = symbol if _is_money(metric) else ""
    suffix, short, full = ("%", ".1f", ".1f") if metric == "margin" else ("", ".3s", ",.0f")
    if not prefix and not suffix and len(data) and data[metric].abs().max() < 10_000:
        short = ",.0f"  # show 18 employees and not 18.0
    colors = [BLUE if value >= 0 else RED for value in data[metric]]
    figure = go.Figure(go.Bar(
        x=data[metric], y=data[label].astype(str), orientation="h", width=0.6,
        marker={"color": colors, "cornerradius": 4}, texttemplate=f"{prefix}%{{x:{short}}}{suffix}", textposition="outside",
        cliponaxis=False, hovertemplate=f"%{{y}}: {prefix}%{{x:{full}}}{suffix}<extra></extra>"))
    figure.update_xaxes(tickprefix=prefix, ticksuffix=suffix, tickformat="~s", nticks=6)
    if len(data):  # leave room for the labels outside the bars
        low, high = min(0, data[metric].min()), max(0, data[metric].max())
        room = (high - low or 1) * 0.16
        figure.update_xaxes(range=[low - room if low < 0 else 0, high + room if high > 0 else 0])
    figure.update_yaxes(showgrid=False, type="category")
    return _style(figure, title, height=max(240, 110 + 34 * len(data)))


def margin_bars(table: pd.DataFrame, label: str, title: str) -> go.Figure:
    """Profit margin per group."""
    data = table.dropna(subset=["margin"]).sort_values("margin")
    colors = [BLUE if value >= 0 else RED for value in data["margin"]]
    figure = go.Figure(go.Bar(
        x=data["margin"], y=data[label].astype(str), orientation="h", width=0.6,
        marker={"color": colors, "cornerradius": 4}, texttemplate="%{x:.1f}%", textposition="outside",
        cliponaxis=False, hovertemplate="%{y}: %{x:.1f}%<extra></extra>"))
    figure.update_xaxes(ticksuffix="%")
    figure.update_yaxes(showgrid=False, type="category")
    return _style(figure, title, height=max(240, 110 + 34 * len(data)))


def yearly_bars(years: pd.DataFrame, symbol: str = "$") -> go.Figure:
    """Revenue and profit per year."""
    figure = go.Figure()
    for column, color in (("revenue", BLUE), ("profit", ORANGE)):
        if years[column].notna().any():
            figure.add_bar(x=years["year"].astype(str), y=years[column], name=METRICS[column],
                           marker={"color": color, "cornerradius": 4}, texttemplate=f"{symbol}%{{y:.3s}}",
                           textposition="outside", cliponaxis=False,
                           hovertemplate=f"%{{x}}: {symbol}%{{y:,.0f}}")
    figure.update_xaxes(showgrid=False, type="category")
    figure.update_yaxes(tickprefix=symbol, tickformat="~s")
    return _style(figure, "Revenue and profit by year")


def stock_status_bars(summary: dict[str, float | int]) -> go.Figure:
    """Number of products per stock status. The label carries the meaning, not only the colour."""
    keys = {OUT_OF_STOCK: "out_of_stock", LOW: "low_stock", HEALTHY: "in_stock", NO_RECORD: "no_record"}
    names = list(keys)[::-1]
    figure = go.Figure(go.Bar(
        x=[summary[keys[name]] for name in names], y=names, orientation="h", width=0.6,
        marker={"color": [STATUS_COLORS[name] for name in names], "cornerradius": 4},
        texttemplate="%{x:,}", textposition="outside", cliponaxis=False,
        hovertemplate="%{y}: %{x:,} products<extra></extra>"))
    figure.update_yaxes(showgrid=False)
    return _style(figure, "Products by stock status", 260)


def stock_histogram(levels: pd.DataFrame) -> go.Figure:
    """Distribution of stock quantities across products."""
    figure = go.Figure(go.Histogram(
        x=levels["stock_quantity"].dropna(), nbinsx=25, marker={"color": BLUE, "line": {"color": SURFACE, "width": 2}},
        hovertemplate="%{x} units: %{y} products<extra></extra>"))
    figure.update_layout(bargap=0)
    figure = _style(figure, "How many units each product has in stock", 320)
    figure.update_layout(bargap=0.03, margin_b=68)
    figure.update_xaxes(title="Units in stock")
    figure.update_yaxes(title="Products")
    return figure
