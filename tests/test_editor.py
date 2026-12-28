"""Adding, changing and deleting single records, on the small shop from conftest."""

from datetime import date, timedelta

import pytest
from sqlalchemy import create_engine, text

from database import editor, queries
from database.connection import create_read_engine, create_write_engine
from database.editor import EditError, OrderLine
from database.importer import import_transactions
from src.query_engine import BusinessData, QueryError, run_tool, understand_question

DAY = date(2025, 2, 20)


@pytest.fixture
def engine(cleaned, database_url):
    writer = create_write_engine(database_url)
    import_transactions(writer, cleaned, "test.csv")
    yield writer
    writer.dispose()


def product(engine, product_id):
    return queries.load_catalogue(engine)[product_id]


def test_customer_can_be_added_changed_and_deleted(engine):
    customer = editor.save_customer(engine, "  Biskra   Bikes ", "South")
    assert queries.find_customers(engine, "biskra")[customer]["customer_name"] == "Biskra Bikes"
    assert editor.save_customer(engine, "Biskra Bikes 2", "North", customer) == customer
    assert queries.find_customers(engine, "Bikes 2")[customer]["region"] == "North"
    editor.delete_customer(engine, customer)
    assert not queries.find_customers(engine, "Biskra")


def test_new_ids_are_the_next_free_numbers(engine):
    first = editor.save_product(engine, "Chair", "Furniture")
    assert int(editor.save_product(engine, "Shelf", "Furniture")) == int(first) + 1
    # The shop has the orders 1 to 4.
    assert editor.add_order(engine, "C1", DAY, "Shipped", [OrderLine("P2", 1, 50)]) == "5"


@pytest.mark.parametrize("action, message", [
    (lambda engine: editor.save_customer(engine, " ", "South"), "customer name"),
    (lambda engine: editor.save_customer(engine, "Ali", None), "region"),
    (lambda engine: editor.save_customer(engine, "Ali", "South", "missing"), "no longer exists"),
    (lambda engine: editor.save_product(engine, "Chair", ""), "category"),
    (lambda engine: editor.save_product(engine, "Chair", "Furniture", unit_cost=-1), "negative"),
    (lambda engine: editor.save_product(engine, "Chair", "Furniture", stock_quantity=float("nan")), "negative"),
    (lambda engine: editor.save_product(engine, "desk", "Furniture"), "already a product"),
    (lambda engine: editor.delete_customer(engine, "C1"), "2 orders"),
    (lambda engine: editor.delete_product(engine, "P1"), "has been sold"),
    (lambda engine: editor.add_order(engine, "C1", DAY, "Shipped", []), "at least one product"),
    (lambda engine: editor.add_order(engine, "C1", DAY, "Lost", [OrderLine("P2", 1, 50)]), "status"),
    (lambda engine: editor.add_order(engine, "C1", DAY, "Shipped", [OrderLine("P2", 0, 50)]), "more than 0"),
    (lambda engine: editor.add_order(engine, "C1", DAY, "Shipped", [OrderLine("P2", 1, 50, 1.5)]), "discount"),
    (lambda engine: editor.add_order(engine, "C1", DAY, "Shipped", [OrderLine("P2", 1, 50), OrderLine("P1", 6, 100)]),
     "only 5 units of Desk"),
    (lambda engine: editor.add_order(engine, "C1", date.today() + timedelta(days=1), "Shipped",
                                     [OrderLine("P2", 1, 50)]), "future"),
])
def test_wrong_changes_are_explained_and_change_nothing(engine, action, message):
    def everything():
        with engine.connect() as connection:
            return [connection.execute(text(f"SELECT * FROM {name}")).all()
                    for name in ("customers", "products", "orders", "order_items", "import_log")]

    before = everything()
    with pytest.raises(EditError, match=message):
        action(engine)
    assert everything() == before


def test_order_is_calculated_and_taken_from_stock(engine):
    order = editor.add_order(engine, "C2", DAY, "Shipped", [OrderLine("P2", 2, 50, 0.1), OrderLine("P1", 1, 100)])
    sales = queries.load_sales(engine)
    lines = sales[sales["order_id"] == order].set_index("product_id")
    # The latest cost of a lamp is 200 / 10 = 20, and of a desk 60.
    assert lines.loc["P2", ["total_revenue", "cost", "profit"]].tolist() == [90, 40, 50]
    assert lines.loc["P1", ["total_revenue", "cost", "profit"]].tolist() == [100, 60, 40]
    assert set(lines["region"]) == {"South"}
    assert (product(engine, "P1")["stock_quantity"], product(engine, "P2")["stock_quantity"]) == (4, 38)


def test_cancelling_and_deleting_give_the_units_back_once(engine):
    order = editor.add_order(engine, "C2", DAY, "Shipped", [OrderLine("P2", 3, 50)])
    editor.update_order(engine, order, DAY, "Cancelled")
    assert product(engine, "P2")["stock_quantity"] == 40
    editor.delete_order(engine, order)
    assert product(engine, "P2")["stock_quantity"] == 40
    assert order not in queries.find_orders(engine)
    other = editor.add_order(engine, "C2", DAY, "Shipped", [OrderLine("P2", 3, 50)], change_stock=False)
    assert product(engine, "P2")["stock_quantity"] == 40
    editor.update_order(engine, other, DAY - timedelta(days=1), "In process")
    assert product(engine, "P2")["stock_quantity"] == 40
    assert queries.find_orders(engine, other)[other]["order_date"] == DAY - timedelta(days=1)


def test_unknown_stock_and_cost_stay_unknown(engine):
    new = editor.save_product(engine, "Chair", "Furniture", sale_price=30)
    order = editor.add_order(engine, "C1", DAY, "Shipped", [OrderLine(new, 2, 30)])
    sales = queries.load_sales(engine)
    assert sales[sales["order_id"] == order]["profit"].isna().all()
    assert product(engine, new)["stock_quantity"] is None


def test_the_last_order_cannot_be_deleted(engine):
    for order in ("1", "2", "3"):
        editor.delete_order(engine, order, change_stock=False)
    with pytest.raises(EditError, match="only order"):
        editor.delete_order(engine, "4")


def test_price_comes_from_the_product_or_the_last_sale(engine):
    assert queries.usual_price(engine, product(engine, "P1")) == 100
    editor.save_product(engine, "Desk", "Furniture", sale_price=120, product_id="P1")
    assert queries.usual_price(engine, product(engine, "P1")) == 120


def test_search_treats_special_characters_as_text(engine):
    editor.save_customer(engine, "100% Bikes", "South")
    assert len(queries.find_customers(engine, "%")) == 1
    assert queries.find_customers(engine, "'; DROP TABLE customers; --") == {}


def test_every_change_is_in_the_history_and_reloads_the_pages(engine):
    before = queries.data_version(engine)
    editor.save_product(engine, "Desk", "Furniture", stock_quantity=8, product_id="P1")
    assert queries.data_version(engine) == before + 1
    assert queries.import_history(engine).iloc[0]["source_name"] == "Changed product Desk (P1) stock from 5 to 8"


def test_edited_details_survive_an_import_of_more_sales(engine, cleaned):
    editor.save_customer(engine, "Ali", "North", "C1")
    editor.save_product(engine, "Desk", "Furniture", sale_price=120, stock_quantity=5, product_id="P1")
    import_transactions(engine, cleaned, "again.csv", "add")
    assert queries.find_customers(engine, "Ali")["C1"]["customer_name"] == "Ali"
    assert product(engine, "P1")["sale_price"] == 120


def test_the_reading_connection_cannot_edit(engine, database_url):
    reader = create_read_engine(database_url)
    with pytest.raises(Exception, match="readonly"):
        editor.save_customer(reader, "Ali", "South")
    reader.dispose()


def test_a_database_from_an_older_version_is_updated(tmp_path):
    url = f"sqlite:///{(tmp_path / 'old.db').as_posix()}"
    old = create_engine(url)
    with old.begin() as connection:
        connection.execute(text("CREATE TABLE customers (customer_id VARCHAR(64) PRIMARY KEY, region VARCHAR(120))"))
        connection.execute(text("INSERT INTO customers VALUES ('7', 'South')"))
    old.dispose()
    for _ in range(2):  # opening it again must also work
        engine = create_write_engine(url)
        assert queries.find_customers(engine)["7"]["customer_name"] is None
        engine.dispose()


def test_algeria_can_be_chosen_and_has_no_sales_until_the_first_order(engine):
    assert {"Algeria", "Tunisia", "North"} <= set(queries.regions(engine))

    def ask(question):
        data = BusinessData(queries.load_sales(engine), queries.load_products(engine))
        return run_tool(data, *understand_question(question, data))

    for question in ("What are the sales in Algeria?", "Compare sales in Algeria and North"):
        with pytest.raises(QueryError, match="no sales in Algeria yet"):
            ask(question)
    customer = editor.save_customer(engine, "Biskra Bikes", "Algeria")
    editor.add_order(engine, customer, DAY, "Shipped", [OrderLine("P2", 2, 50)])
    assert "Total revenue is $100." in ask("What are the sales in Algeria?").facts
