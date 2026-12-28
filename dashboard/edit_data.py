"""Page 9: add and change customers, products and orders."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date

import streamlit as st
from sqlalchemy.exc import SQLAlchemyError

from dashboard.common import get_read_engine, get_settings, get_write_engine, page_header, plain, show_table
from database import editor, queries
from database.editor import EditError, OrderLine
from src.formatting import money
from src.schema import UNKNOWN

ADD, CHANGE = "Add new", "Change or delete"
RECENT_DAYS = 60


def _save(action: Callable[[], object], message: str) -> None:
    """Run a change. On success, empty the form and show the message at the top of the page."""
    try:
        result = action()
    except EditError as error:
        st.error(plain(str(error)), icon=":material/error:")
    except SQLAlchemyError:
        st.error("The change could not be saved. Nothing was changed.", icon=":material/error:")
    else:
        st.session_state["edit_message"] = message.replace("{id}", str(result))
        st.session_state["edit_round"] = st.session_state.get("edit_round", 0) + 1
        st.session_state.pop("assistant_history", None)  # old answers no longer match the data
        st.rerun()


def _key(name: str) -> str:
    """Every saved change gives the controls new names, so the next form starts empty."""
    return f"{name}_{st.session_state.get('edit_round', 0)}"


def _what_to_do(kind: str) -> str:
    return st.segmented_control(f"What do you want to do with {kind}?", [ADD, CHANGE], default=ADD, required=True,
                                key=f"mode_{kind}")


def _delete(name: str, record: str, action: Callable[[], object]) -> None:
    """A delete button that works only after a tick."""
    with st.expander(f"Delete this {name}"):
        sure = st.checkbox(f"Yes, delete this {name}. This cannot be undone.", key=_key(f"sure_{name}_{record}"))
        if st.button(f"Delete {name}", disabled=not sure, icon=":material/delete:", key=f"delete_{name}"):
            _save(action, f"The {name} was deleted.")


def complete(typed: str | None, options: list[str]) -> str | None:
    """Turn 'alg' or 'algeria' into 'Algeria' when only one option fits. Any other text is a new value."""
    text = " ".join((typed or "").split()).lower()
    if not text:
        return None
    same = [option for option in options if option.lower() == text]
    fits = same or [option for option in options if option.lower().startswith(text)]
    return fits[0] if len(fits) == 1 else typed


def _choose(options: list[str], label: str, key: str, current: str | None = None, help_text: str | None = None):
    """A list in which a new value can also be typed."""
    if current and current not in options:
        options = [current, *options]
    typed = st.selectbox(label, options, index=options.index(current) if current else None, key=key,
                         accept_new_options=True, placeholder="Choose one, or type a new one", help=help_text)
    return complete(typed, options)


def _customer_label(row: dict) -> str:
    return queries.customer_label(row["customer_id"], row.get("customer_name"), row["region"])


def _customer_fields(prefix: str, row: dict | None = None) -> tuple[str, str | None]:
    row = row or {}
    left, right = st.columns(2)
    with left:
        name = st.text_input("Customer name *", row.get("customer_name") or "", key=f"{prefix}_name",
                             placeholder="For example: Biskra Bikes")
    with right:
        region = _choose(queries.regions(get_read_engine()), "Region *", f"{prefix}_region", row.get("region"))
    return name, region


def _customers() -> None:
    engine = get_write_engine()
    if _what_to_do("customers") == ADD:
        with st.form(_key("new_customer"), border=True):
            name, region = _customer_fields(_key("new_customer"))
            if st.form_submit_button("Save customer", type="primary", icon=":material/save:"):
                _save(lambda: editor.save_customer(engine, name, region), f"Customer {name} ({region}) was added with number {{id}}.")
        return
    words = st.text_input("Search by name, number or region", key="find_customer", icon=":material/search:")
    found = queries.find_customers(get_read_engine(), words)
    if not found:
        st.info("No customer matches your search.", icon=":material/search_off:")
        return
    chosen = st.selectbox("Customer", list(found), format_func=lambda key: _customer_label(found[key]),
                          help="The list shows up to 50 customers. Search to find the others.")
    with st.form(f"customer_{chosen}", border=True):
        name, region = _customer_fields(_key(f"customer_{chosen}"), found[chosen])
        if st.form_submit_button("Save changes", type="primary", icon=":material/save:"):
            _save(lambda: editor.save_customer(engine, name, region, chosen), f"Customer {name} ({region}) was changed.")
    _delete("customer", chosen, lambda: editor.delete_customer(engine, chosen))


def _product_fields(prefix: str, catalogue: dict[str, dict], row: dict | None = None) -> dict:
    row, symbol = row or {}, get_settings().currency_symbol
    categories = sorted({item["product_category"] for item in catalogue.values()})
    suppliers = sorted({item["supplier"] for item in catalogue.values()} - {UNKNOWN})
    values = {}
    left, middle, right = st.columns(3)
    with left:
        values["name"] = st.text_input("Product name *", row.get("product_name", ""), key=f"{prefix}_name",
                                       placeholder="For example: City Bike Red, 42")
    with middle:
        values["category"] = _choose(categories, "Category *", f"{prefix}_category", row.get("product_category"))
    with right:
        supplier = row.get("supplier")
        values["supplier"] = _choose(suppliers, "Supplier", f"{prefix}_supplier",
                                     None if supplier == UNKNOWN else supplier, "The company you buy it from.")
    numbers = (
        ("sale_price", f"Selling price ({symbol})", 0.01, "%.2f", "What a customer pays for one unit."),
        ("unit_cost", f"Cost ({symbol})", 0.01, "%.2f", "What one unit costs you. Profit is price minus cost."),
        ("stock_quantity", "In stock", 1.0, "%.0f", "How many units you have now."),
        ("reorder_point", "Low-stock limit", 1.0, "%.0f", "The app warns you when the stock is at or below this."),
    )
    for column, (field, label, step, style, help_text) in zip(st.columns(4), numbers):
        value = row.get(field)
        values[field] = column.number_input(label, min_value=0.0, value=None if value is None else float(value),
                                            step=step, format=style, help=help_text, key=f"{prefix}_{field}",
                                            placeholder="Not known")
    return values


def _products() -> None:
    engine, catalogue = get_write_engine(), queries.load_catalogue(get_read_engine())
    if _what_to_do("products") == ADD:
        with st.form(_key("new_product"), border=True):
            values = _product_fields(_key("new_product"), catalogue)
            if st.form_submit_button("Save product", type="primary", icon=":material/save:"):
                _save(lambda: editor.save_product(engine, **values),
                      f"Product {values['name']} ({values['category']}) was added with number {{id}}.")
        return
    if not catalogue:
        st.info("There are no products yet.", icon=":material/info:")
        return
    chosen = st.selectbox("Product (click and type to search)", list(catalogue),
                          format_func=lambda key: f"{catalogue[key]['product_name']} ({key})")
    with st.form(f"product_{chosen}", border=True):
        values = _product_fields(_key(f"product_{chosen}"), catalogue, catalogue[chosen])
        if st.form_submit_button("Save changes", type="primary", icon=":material/save:"):
            _save(lambda: editor.save_product(engine, **values, product_id=chosen),
                  f"Product {values['name']} was changed.")
    _delete("product", chosen, lambda: editor.delete_product(engine, chosen))


def _new_order() -> None:
    engine, reader, symbol = get_write_engine(), get_read_engine(), get_settings().currency_symbol
    catalogue = queries.load_catalogue(reader)
    st.markdown("**1. Who is buying?**")
    left, right = st.columns(2)
    words = left.text_input("Search by name, number or region", key=_key("order_words"), icon=":material/search:")
    customers = queries.find_customers(reader, words)
    customer = right.selectbox("Customer *", list(customers), index=None, key=_key("order_customer"),
                               format_func=lambda key: _customer_label(customers[key]), placeholder="Choose a customer",
                               help="Not in the list? Add the customer first, in the Customers tab.")
    st.markdown("**2. What are they buying?**")
    products = st.multiselect("Products *", list(catalogue), key=_key("order_products"),
                              format_func=lambda key: catalogue[key]["product_name"],
                              placeholder="Choose one or more products")
    lines, total = [], 0.0
    for product_id in products:
        product = catalogue[product_id]
        name, amount, price, discount, result = st.columns([3, 1.4, 1.6, 1.4, 1.4], vertical_alignment="bottom")
        stock = product["stock_quantity"]
        name.markdown(f"**{plain(product['product_name'])}**  \n:gray[In stock: {'unknown' if stock is None else f'{stock:,.0f}'}]")
        quantity = amount.number_input("Quantity", min_value=1, value=1, step=1, key=_key(f"quantity_{product_id}"))
        unit_price = price.number_input(f"Price ({symbol})", min_value=0.0, step=0.01, format="%.2f",
                                        value=round(queries.usual_price(reader, product) or 0.0, 2),
                                        key=_key(f"price_{product_id}"))
        percent = discount.number_input("Discount (%)", min_value=0, max_value=100, value=0,
                                        key=_key(f"discount_{product_id}"))
        subtotal = quantity * unit_price * (1 - percent / 100)
        result.metric("Subtotal", money(subtotal, symbol, 2), border=False)
        lines.append(OrderLine(product_id, quantity, unit_price, percent / 100))
        total += subtotal
    st.markdown("**3. When?**")
    left, right = st.columns(2)
    today, last = date.today(), queries.last_order_date(reader)
    old_data = last is not None and (today - last).days > RECENT_DAYS
    day = left.date_input("Order date *", last if old_data else today, max_value=today, key=_key("order_day"))
    status = right.selectbox("Status *", editor.ORDER_STATUSES, key=_key("order_status"),
                             help="Cancelled and returned orders do not count as sales.")
    if old_data:
        st.caption(f"The newest order in your data is from {last:%Y-%m-%d}, so this date is filled in. With a later date, "
                   "\"this month\" on all pages moves to the month of the new order.")
    move = st.checkbox("Take these units out of the stock", value=True, key=_key("order_stock"))
    if products:
        st.metric("Order total", money(total, symbol, 2))
    if st.button("Save order", type="primary", icon=":material/save:", disabled=not (customer and products)):
        _save(lambda: editor.add_order(engine, customer, day, status, lines, move), "Order {id} was saved.")
    if not (customer and products):
        st.caption("Choose a customer and at least one product to save the order.")


def _change_order() -> None:
    engine, symbol = get_write_engine(), get_settings().currency_symbol
    words = st.text_input("Search by order number, customer number or customer name", key="find_order",
                          icon=":material/search:")
    found = queries.find_orders(get_read_engine(), words)
    if not found:
        st.info("No order matches your search.", icon=":material/search_off:")
        return

    def label(key: str) -> str:
        row = found[key]
        return f"Order {key}, {row['order_date']:%Y-%m-%d}, {_customer_label(row)}, {row['order_status']}"

    chosen = st.selectbox("Order", list(found), format_func=label,
                          help="The list shows the 50 newest orders. Search to find the others.")
    order = found[chosen]
    show_table(queries.order_lines(get_read_engine(), chosen), symbol)
    statuses = editor.ORDER_STATUSES
    if order["order_status"] not in statuses:
        statuses = [order["order_status"], *statuses]
    with st.form(f"order_{chosen}", border=True):
        left, right = st.columns(2)
        day = left.date_input("Order date *", order["order_date"], max_value=max(date.today(), order["order_date"]),
                              key=_key(f"day_{chosen}"))
        status = right.selectbox("Status *", statuses, statuses.index(order["order_status"]),
                                 key=_key(f"status_{chosen}"),
                                 help="Cancelled and returned orders do not count as sales.")
        move = st.checkbox("Correct the stock as well (a cancelled order gives its units back)", value=True,
                           key=_key(f"stock_{chosen}"))
        if st.form_submit_button("Save changes", type="primary", icon=":material/save:"):
            _save(lambda: editor.update_order(engine, chosen, day, status, move), f"Order {chosen} was changed.")
    st.caption("To change the products of an order, delete it and add it again.")
    _delete("order", chosen, lambda: editor.delete_order(engine, chosen))


def render() -> None:
    page_header("Add and Edit", "Add or change your customers, products and orders. All pages update by themselves.",
                "Choose what you want to work on: customers, products or orders.\n\n"
                "Fields with a star (*) must be filled in. Other fields can stay empty.\n\n"
                "A customer with orders and a product that was sold cannot be deleted, because the sales history needs "
                "them.\n\nOnly you can change data. The AI assistant can only read it.")
    message = st.session_state.pop("edit_message", None)
    # The place for the message always exists. Otherwise the tabs would move and jump back to the first one.
    place = st.empty()
    if message:
        place.success(plain(message), icon=":material/check_circle:")
    try:
        get_write_engine()
    except (SQLAlchemyError, ValueError):
        st.error("The database could not be opened. Check DATABASE_URL in the .env file.", icon=":material/error:")
        return
    customers, products, orders = st.tabs([":material/person: Customers", ":material/inventory_2: Products",
                                           ":material/shopping_cart: Orders"])
    with customers:
        _customers()
    with products:
        _products()
    with orders:
        if _what_to_do("orders") == ADD:
            _new_order()
        else:
            _change_order()
