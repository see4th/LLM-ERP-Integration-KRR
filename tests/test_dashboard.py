"""Open every page with a small database and use its main controls."""

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from config.settings import EMPLOYEES_FILE, PROJECT_ROOT, PURCHASES_FILE, SAMPLE_DIR
from database.connection import create_write_engine
from database.importer import import_company_records, import_transactions
from src.company_records import read_employees, read_purchases
from src.preprocessing import clean, read_csv

PAGES = ["overview", "sales", "inventory", "finance", "human_resources", "procurement", "assistant", "reports",
         "edit_data", "data_management"]


@pytest.fixture
def empty_app(database_url, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", database_url)
    for name in ("LLM_API_KEY", "LLM_MODEL"):
        monkeypatch.setenv(name, "")
    st.cache_resource.clear()
    st.cache_data.clear()
    yield database_url
    st.cache_resource.clear()


@pytest.fixture
def app(empty_app):
    data, _ = clean(read_csv(SAMPLE_DIR / "sample_transactions.csv"))
    engine = create_write_engine(empty_app)
    import_transactions(engine, data, "sample.csv")
    import_company_records(engine, read_employees(EMPLOYEES_FILE), read_purchases(PURCHASES_FILE))
    engine.dispose()


def open_page(name: str) -> AppTest:
    script = f"from dashboard import {name}\n{name}.render()"
    page = AppTest.from_string(script, default_timeout=60).run()
    assert not page.exception, page.exception
    return page


@pytest.mark.parametrize("name", PAGES)
def test_page_opens(app, name):
    page = open_page(name)
    assert page.title[0].value and not page.error


@pytest.mark.parametrize("name", PAGES[:-2])
def test_page_explains_an_empty_database(empty_app, name):
    page = open_page(name)
    assert "database is empty" in page.info[0].value


def test_whole_application_starts(app):
    page = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=60).run()
    assert not page.exception and page.title[0].value == "Overview"


def test_filters_change_the_figures(app):
    page = open_page("overview")
    before = page.metric[0].value
    page.sidebar.multiselect[0].select("Canada").run()
    assert not page.exception and page.metric[0].value != before


def test_assistant_answers_and_clears(app):
    page = open_page("assistant")
    page.chat_input[0].set_value("What is the average profit margin?").run()
    assert not page.exception and len(page.chat_message) == 2
    page.chat_input[0].set_value("Compare sales between different regions.").run()
    assert not page.exception and len(page.chat_message) == 4
    next(button for button in page.button if button.label == "Clear conversation").click().run()
    assert not page.exception and len(page.chat_message) == 0


def test_every_example_question_works(app):
    from dashboard.assistant import EXAMPLES

    page = open_page("assistant")
    for number, _ in enumerate(EXAMPLES, start=1):
        page.button(key=f"example_{number - 1}").click().run()
        assert not page.exception and len(page.chat_message) == 2 * number


def test_pdf_report_can_be_created(app):
    page = open_page("reports")
    page.button[0].click().run()
    assert not page.exception and "PDF report is ready" in page.success[0].value


def test_low_stock_rule_can_be_changed(app):
    page = open_page("inventory")
    before = page.metric[4].value
    page.sidebar.radio[0].set_value("threshold").run()
    page.sidebar.number_input[0].set_value(100_000).run()
    assert not page.exception and page.metric[4].value != before


def test_messy_upload_is_cleaned_and_imported(app):
    page = open_page("data_management")
    content = (SAMPLE_DIR / "messy_transactions.csv").read_bytes()
    page.file_uploader[0].set_value(("messy.csv", content, "text/csv")).run()
    assert not page.exception and [metric.value for metric in page.metric] == ["123", "115", "8"]
    next(button for button in page.button if button.label == "Import data").click().run()
    assert not page.exception and "Imported 115" in page.success[0].value


def test_wrong_upload_is_explained(app):
    page = open_page("data_management")
    page.file_uploader[0].set_value(("wrong.csv", b"a,b\n1,2\n", "text/csv")).run()
    assert not page.exception and "missing required columns" in page.error[0].value


def test_several_regions_can_be_chosen_one_after_the_other(app):
    page = open_page("overview")
    for choice in (["Canada"], ["Canada", "France"], ["Canada", "France", "Germany"]):
        page.sidebar.multiselect[0].set_value(choice).run()
        assert page.sidebar.multiselect[0].value == choice


@pytest.mark.parametrize("change", ["all orders cancelled", "no costs", "no stock", "one row"])
@pytest.mark.parametrize("name", PAGES)
def test_pages_handle_unusual_data(empty_app, change, name):
    raw = read_csv(SAMPLE_DIR / "sample_transactions.csv").head(200)
    if change == "all orders cancelled":
        raw["Order Status"] = "Cancelled"
    elif change == "no costs":
        raw = raw.drop(columns=["Cost", "Profit"], errors="ignore")
    elif change == "no stock":
        raw = raw.drop(columns=["Stock Quantity", "Reorder Point"])
    else:
        raw = raw.head(1)
    engine = create_write_engine(empty_app)
    import_transactions(engine, clean(raw)[0], "unusual.csv")
    engine.dispose()
    page = open_page(name)
    if name == "assistant":
        from dashboard.assistant import EXAMPLES
        for number in range(len(EXAMPLES)):
            page.button(key=f"example_{number}").click().run()
            assert not page.exception, page.exception
    if name == "reports":
        page.button[0].click().run()
        assert not page.exception, page.exception


def test_drafts_change_with_planning_ahead(app):
    page = open_page("procurement")
    before = len(page.dataframe[0].value)
    page.slider[0].set_value(100).run()
    assert not page.exception and len(page.dataframe[0].value) > before


def control(items, start):
    """Find a control by the first part of its key, because every saved change renames the controls."""
    return next(item for item in items if (item.key or "").startswith(start))


def press(page, label):
    next(button for button in page.button if button.label == label).click().run()
    assert not page.exception, page.exception


def test_add_customer_product_and_order_through_the_page(app):
    page = open_page("edit_data")
    control(page.text_input, "new_customer").set_value("Biskra Bikes")
    control(page.selectbox, "new_customer").set_value("Canada")
    press(page, "Save customer")
    assert "Biskra Bikes \\(Canada\\) was added" in page.success[0].value

    control(page.text_input, "new_product").set_value("City Bike")
    control(page.selectbox, "new_product").set_value("Bikes")
    next(item for item in page.number_input if item.label.startswith("Selling price")).set_value(200.0)
    next(item for item in page.number_input if item.label == "In stock").set_value(5.0)
    press(page, "Save product")
    assert "City Bike \\(Bikes\\) was added" in page.success[0].value

    control(page.text_input, "order_words").set_value("Biskra").run()
    box = control(page.selectbox, "order_customer")
    box.set_value(next(option for option in box.options if "Biskra Bikes" in option)).run()
    control(page.multiselect, "order_products").select("City Bike").run()
    control(page.number_input, "quantity").set_value(2).run()
    assert next(item for item in page.metric if item.label == "Order total").value == "$400.00"
    press(page, "Save order")
    assert page.success and "was saved" in page.success[0].value


def test_mistakes_on_the_edit_page_are_explained(app):
    page = open_page("edit_data")
    press(page, "Save customer")
    assert "Please fill in the customer name" in page.error[0].value


def test_product_can_be_changed_and_delete_needs_a_tick(app):
    page = open_page("edit_data")
    page.segmented_control(key="mode_products").set_value("Change or delete").run()
    assert next(button for button in page.button if button.label == "Delete product").disabled
    next(item for item in page.number_input if item.label == "In stock").set_value(1234.0)
    press(page, "Save changes")
    assert "was changed" in page.success[0].value


def test_filters_can_be_cleared(app):
    page = open_page("overview")
    before = page.metric[0].value
    page.sidebar.multiselect[0].select("Canada").run()
    press(page, "Clear filters")
    assert page.metric[0].value == before and page.sidebar.multiselect[0].value == []


@pytest.mark.parametrize("typed, expected", [
    ("Alg", "Algeria"), ("algeria ", "Algeria"), ("Mo", "Mo"), ("Spain", "Spain"), ("", None), (None, None),
])
def test_typed_choices_are_completed_only_when_one_option_fits(typed, expected):
    from dashboard.edit_data import complete

    assert complete(typed, ["Algeria", "Monaco", "Morocco"]) == expected
