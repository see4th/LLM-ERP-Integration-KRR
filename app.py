"""ERP Business Assistant. Start with:  streamlit run app.py"""

import streamlit as st

from config.settings import PROJECT_ROOT
from dashboard import (
    assistant, data_management, edit_data, finance, human_resources, inventory, overview, procurement,
    reports, sales,
)
from dashboard.common import apply_style, get_settings

st.set_page_config(page_title="ERP Business Assistant", page_icon=":material/monitoring:", layout="wide")
apply_style()
st.logo(str(PROJECT_ROOT / "assets" / "logo.svg"), size="large")

try:
    get_settings()
except ValueError as error:
    st.error(f"There is a mistake in the .env file. {error}", icon=":material/error:")
    st.stop()

pages = {
    "overview": st.Page(overview.render, title="Overview", icon=":material/dashboard:", url_path="overview",
                        default=True),
    "sales": st.Page(sales.render, title="Sales Analytics", icon=":material/trending_up:", url_path="sales"),
    "inventory": st.Page(inventory.render, title="Inventory Management", icon=":material/inventory_2:",
                         url_path="inventory"),
    "finance": st.Page(finance.render, title="Finance", icon=":material/account_balance:", url_path="finance"),
    "staff": st.Page(human_resources.render, title="Human Resources", icon=":material/groups:", url_path="staff"),
    "procurement": st.Page(procurement.render, title="Procurement", icon=":material/local_shipping:",
                           url_path="procurement"),
    "assistant": st.Page(assistant.render, title="AI Business Assistant", icon=":material/forum:",
                         url_path="assistant"),
    "reports": st.Page(reports.render, title="Reports", icon=":material/description:", url_path="reports"),
    "edit": st.Page(edit_data.render, title="Add and Edit", icon=":material/edit_square:", url_path="edit"),
    "data": st.Page(data_management.render, title="Data Management", icon=":material/database:", url_path="data"),
}
st.session_state["pages"] = pages  # lets a page show links to other pages
st.navigation({
    "See your business": [pages[name] for name in ("overview", "sales", "inventory", "finance", "staff", "procurement")],
    "Ask and share": [pages["assistant"], pages["reports"]],
    "Change your data": [pages["edit"], pages["data"]],
}).run()
