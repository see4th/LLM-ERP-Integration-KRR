"""ERP Business Assistant. Start with:  streamlit run app.py"""

import streamlit as st

from config.settings import PROJECT_ROOT
from dashboard import (
    assistant, data_management, finance, human_resources, inventory, overview, procurement, reports, sales,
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

navigation = st.navigation([
    st.Page(overview.render, title="Overview", icon=":material/dashboard:", url_path="overview", default=True),
    st.Page(sales.render, title="Sales Analytics", icon=":material/trending_up:", url_path="sales"),
    st.Page(inventory.render, title="Inventory Management", icon=":material/inventory_2:", url_path="inventory"),
    st.Page(finance.render, title="Finance", icon=":material/account_balance:", url_path="finance"),
    st.Page(human_resources.render, title="Human Resources", icon=":material/groups:", url_path="staff"),
    st.Page(procurement.render, title="Procurement", icon=":material/local_shipping:", url_path="procurement"),
    st.Page(assistant.render, title="AI Business Assistant", icon=":material/forum:", url_path="assistant"),
    st.Page(reports.render, title="Reports", icon=":material/description:", url_path="reports"),
    st.Page(data_management.render, title="Data Management", icon=":material/database:", url_path="data"),
])
navigation.run()
