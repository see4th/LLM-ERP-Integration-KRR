"""Check the assistant against answers calculated independently from the raw CSV files.

The expected values use only Python's csv and decimal modules. They do not use the
database, Pandas or any calculation code of the application, so a mistake in the
application cannot hide itself.

    python evaluation/run_evaluation.py          demo mode (free)
    python evaluation/run_evaluation.py --ai     AI mode (uses your API key and may cost money)
"""

from __future__ import annotations

import argparse
import csv
import json
import statistics
import sys
import time
from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config.settings import EMPLOYEES_FILE, PURCHASES_FILE, RAW_DATA_FILE, Settings, load_settings  # noqa: E402
from database.connection import create_read_engine  # noqa: E402
from database.queries import has_data, load_customers, load_employees, load_products, load_purchases, load_sales  # noqa: E402
from src.llm_assistant import BusinessAssistant  # noqa: E402
from src.query_engine import BusinessData  # noqa: E402

PAUSE_SECONDS = 9  # free AI keys allow only a few requests per minute
FOLDER = Path(__file__).resolve().parent


def money(value: Decimal, decimals: int = 0) -> str:
    return f"{'-' if value < 0 else ''}${abs(value):,.{decimals}f}"


def expected_answers() -> dict[str, list[str]]:
    """Calculate the texts that each correct answer must contain."""
    with RAW_DATA_FILE.open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))
    for row in rows:
        for column in ("Total Revenue", "Cost", "Quantity"):
            row[column] = Decimal(row[column])
        row["gain"] = row["Total Revenue"] - row["Cost"]

    def total(column: str, by: str | None = None, prefix: str = "", **match: str) -> dict[str, Decimal]:
        sums: dict[str, Decimal] = defaultdict(Decimal)
        for row in rows:
            if row["Order Date"].startswith(prefix) and all(row[key] == value for key, value in match.items()):
                sums[row[by] if by else "all"] += row[column]
        return sums

    def ranked(sums: dict[str, Decimal]) -> list[str]:
        return sorted(sums, key=lambda name: -sums[name])

    months: dict[str, Decimal] = defaultdict(Decimal)
    for row in rows:
        months[row["Order Date"][:7]] += row["Total Revenue"]
    revenue, orders = total("Total Revenue")["all"], len({row["Order ID"] for row in rows})
    products, units = total("Total Revenue", "Product Name"), total("Quantity", "Product Name")
    regions, categories = total("Total Revenue", "Region"), total("gain", "Product Category")
    worst_2024 = total("gain", "Product Name", "2024")
    best_product, last_loser = ranked(products)[0], ranked(worst_2024)[-1]
    top_category = ranked(categories)[0]
    month_label = {key: datetime.strptime(key, "%Y-%m").strftime("%B %Y") for key in months}
    best_month, worst_month = max(months, key=months.get), min(months, key=months.get)

    stock = {row["Product ID"]: (row["Stock Quantity"], row["Reorder Point"]) for row in rows}
    low = [int(amount) for amount, point in stock.values() if amount and int(amount) <= int(float(point))]
    last_day = date.fromisoformat(max(row["Order Date"] for row in rows))
    year_start = (last_day.replace(year=last_day.year - 1) + timedelta(days=1)).isoformat()
    year_gain: dict[str, Decimal] = defaultdict(Decimal)
    for row in rows:
        if row["Order Date"] >= year_start:
            year_gain[row["Product ID"]] += row["gain"]
    losses = [value for value in year_gain.values() if value < 0]

    latest_price: dict[str, tuple] = {}  # product name -> date, order and price of the latest sale
    customers, spent = {row["Customer ID"] for row in rows}, total("Total Revenue", "Order ID")
    for row in rows:
        found = (row["Order Date"], row["Order ID"], Decimal(row["Unit Price"]))
        if row["Product Name"] not in latest_price or found[:2] >= latest_price[row["Product Name"]][:2]:
            latest_price[row["Product Name"]] = found
    prices = {name: found[2] for name, found in latest_price.items()}
    cheapest, largest_order = min(prices, key=prices.get), max(spent, key=spent.get)

    with EMPLOYEES_FILE.open(encoding="utf-8", newline="") as file:
        staff = list(csv.DictReader(file))
    departments: dict[str, int] = defaultdict(int)
    pay: dict[str, Decimal] = defaultdict(Decimal)
    for person in staff:
        departments[person["department"]] += 1
        pay[person["department"]] += Decimal(person["hourly_rate"]) * 2080
    largest = max(departments, key=departments.get)
    other_pay = sum(value for name, value in pay.items() if name not in ("Production", "Production Control"))
    with PURCHASES_FILE.open(encoding="utf-8", newline="") as file:
        bought = [row for row in csv.DictReader(file) if row["status"] != "Rejected"]
    suppliers: dict[str, Decimal] = defaultdict(Decimal)
    for row in bought:
        suppliers[row["supplier"]] += Decimal(row["total"])
    spent_2024 = sum(Decimal(row["total"]) for row in bought if row["order_date"].startswith("2024"))
    low_ids = [key for key, (amount, point) in stock.items() if amount and int(amount) <= int(float(point))]
    draft_count, draft_value = 0, Decimal(0)
    for key in low_ids:
        earlier = sorted((row for row in bought if row["product_id"] == key),
                         key=lambda row: (row["order_date"], row["purchase_id"]))
        arriving = sum(Decimal(row["quantity"]) - Decimal(row["received"]) for row in earlier
                       if row["status"] in ("Pending", "Approved"))
        if earlier and not arriving:
            usual = statistics.median(Decimal(row["quantity"]) for row in earlier)
            enough = 2 * Decimal(stock[key][1]) - Decimal(stock[key][0])
            draft_count, draft_value = draft_count + 1, draft_value + max(usual, enough) * Decimal(earlier[-1]["unit_price"])

    return {
        "cheapest": [cheapest, money(prices[cheapest], 2)],
        "one_price": [money(prices["Mountain-200 Black, 38"], 2)],
        "customers": [f"{len(customers):,} customers"],
        "largest_order": [f"number {largest_order}", money(spent[largest_order], 2)],
        "staff": [f"{len(staff)} employees", f"{largest} with {departments[largest]}"],
        "yearly_pay": [money(sum(pay.values()))],
        "suppliers": [ranked(suppliers)[0], money(max(suppliers.values())), money(sum(suppliers.values()))],
        "spent_2024": [money(spent_2024)],
        "result_2024": [money(total("gain", prefix="2024")["all"] - other_pay)],
        "draft": [f"{len(low_ids)} products", f"{draft_count} should be ordered now, for {money(draft_value)}"],
        "month_revenue": [money(months[max(months)]), month_label[max(months)]],
        "top_revenue_product": [best_product, money(products[best_product])],
        "top_five_units": [name for name in ranked(units)[:5]] + [f"{units[ranked(units)[0]]:,}"],
        "low_stock": [f"{len(low)} products", f"{low.count(0)} of them"],
        "regions": [ranked(regions)[0], money(max(regions.values())), ranked(regions)[-1], money(min(regions.values()))],
        "margin": [f"{total('gain')['all'] / revenue * 100:.1f}%"],
        "best_and_worst_month": [month_label[best_month], money(months[best_month]),
                                 month_label[worst_month], money(months[worst_month])],
        "loss_makers": [f"{len(losses)} products lost money", money(-sum(losses))],
        "revenue": [money(revenue)],
        "orders": [f"{orders:,}"],
        "average_order": [money(revenue / orders, 2)],
        "canada_profit": [money(total("gain", prefix="2024-03", Region="Canada")["all"])],
        "top_category_profit": [top_category, money(categories[top_category])],
        "revenue_2023": [money(total("Total Revenue", prefix="2023")["all"])],
        "latest_march": [money(months[max(key for key in months if key.endswith("-03"))])],
        "last_quarter": [money(sum(months[key] for key in ("2025-01", "2025-02", "2025-03")))],
        "first_quarter_2024": [money(sum(months[key] for key in ("2024-01", "2024-02", "2024-03")))],
        "best_month": [month_label[best_month], money(months[best_month])],
        "one_product": [f"{units['Mountain-200 Black, 38']:,}", money(products["Mountain-200 Black, 38"])],
        "worst_profit_2024": [last_loser, money(worst_2024[last_loser])],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--ai", action="store_true", help="use the configured AI service")
    use_ai = parser.parse_args().ai
    settings = load_settings()
    if use_ai and not settings.llm_configured:
        print("Add LLM_API_KEY and LLM_MODEL to the .env file first.")
        return 2
    if not use_ai:
        settings = Settings(database_url=settings.database_url)
    engine = create_read_engine(settings.database_url)
    if not has_data(engine):
        print("The database is empty. Run: python scripts/setup_database.py")
        return 2
    assistant = BusinessAssistant(BusinessData(
        load_sales(engine), load_products(engine), employees=load_employees(engine),
        purchases=load_purchases(engine), customers=load_customers(engine)), settings)
    expected, lines, passed, seconds, flagged = expected_answers(), [], 0, [], 0
    for number, item in enumerate(json.loads((FOLDER / "questions.json").read_text(encoding="utf-8"))):
        if use_ai and number:
            time.sleep(PAUSE_SECONDS)
        answer = assistant.ask(item["question"])
        text = " ".join(fact for result in answer.results for fact in result.facts + result.private_facts)
        text += " " + " ".join(result.period for result in answer.results)
        missing = [value for value in expected[item["expect"]] if value not in text]
        correct = not missing and answer.mode == assistant.mode
        passed += correct
        flagged += bool(answer.unverified_numbers)
        seconds.append(answer.seconds)
        lines.append(f"| {item['question']} | {'; '.join(expected[item['expect']])} | "
                     f"{'Correct' if correct else 'WRONG: ' + ('; '.join(missing) or answer.notice)} | "
                     f"{answer.seconds:.2f} |")
    summary = [
        f"# Evaluation results ({'AI' if use_ai else 'demo'} mode)", "",
        f"Date: {date.today()}", "", f"- Correct answers: {passed} of {len(lines)}",
        f"- Median response time: {statistics.median(seconds):.2f} seconds (slowest {max(seconds):.2f})",
        *([f"- Answers with numbers that could not be verified: {flagged}"] if use_ai else []), "",
        "Expected values were calculated separately from the raw CSV files.", "",
        "| Question | Expected | Result | Seconds |", "| --- | --- | --- | --- |", *lines, ""]
    output = FOLDER / f"results_{'ai' if use_ai else 'demo'}.md"
    output.write_text("\n".join(summary), encoding="utf-8")
    print("\n".join(summary[4:7]), "\n".join(line for line in lines if "WRONG" in line), f"Saved to {output}", sep="\n")
    return 0 if passed == len(lines) else 1


if __name__ == "__main__":
    raise SystemExit(main())
