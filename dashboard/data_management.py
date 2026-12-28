"""Page 10: upload, check, clean and import data."""

import hashlib
import os
import tempfile
from pathlib import Path

import pandas as pd
import streamlit as st
from sqlalchemy.exc import SQLAlchemyError

from config.settings import RAW_DATA_FILE, SAMPLE_DIR
from dashboard.common import get_read_engine, get_settings, get_write_engine, kpi_cards, page_header, show_table
from database import queries
from database.importer import import_transactions
from scripts.setup_database import load_bundled_dataset
from src.formatting import number
from src.preprocessing import (
    CleaningReport, DataValidationError, clean, list_sqlite_tables, read_csv, read_sqlite_table,
)
from src.report_generator import table_to_csv
from src.schema import COLUMN_TITLES, REQUIRED_COLUMNS

HISTORY_NAMES = {"replace": "File, replaced all data", "add": "File, added to the data", "edit": "Add and Edit page"}
DATABASE_SUFFIXES = (".db", ".sqlite", ".sqlite3")


@st.cache_data(max_entries=3, show_spinner="Reading and checking the file...")
def _prepare(content: bytes, table: str | None) -> tuple[pd.DataFrame, pd.DataFrame, CleaningReport]:
    """Read and clean the file. Returns raw preview, clean data and report."""
    if table is None:
        raw = read_csv(_as_file(content))
    else:
        raw = _with_temporary_file(content, lambda path: read_sqlite_table(path, table))
    cleaned, report = clean(raw)
    return raw.head(100), cleaned, report


def _as_file(content: bytes):
    from io import BytesIO
    return BytesIO(content)


def _with_temporary_file(content: bytes, action):
    """SQLite needs a file on disk, so write one and always delete it."""
    handle, name = tempfile.mkstemp(suffix=".db")
    try:
        with os.fdopen(handle, "wb") as file:
            file.write(content)
        return action(name)
    finally:
        Path(name).unlink(missing_ok=True)


def _show_report(raw: pd.DataFrame, cleaned: pd.DataFrame, report: CleaningReport) -> None:
    kpi_cards([
        ("Rows in the file", number(report.rows_before), None, None),
        ("Rows after cleaning", number(report.rows_after), None, None),
        ("Rows removed", number(report.rows_removed), None, None),
    ])
    preview, checks, statistics = st.tabs(["Preview", "Validation", "Statistics"])
    with preview:
        st.markdown("**Original file (first 100 rows)**")
        st.dataframe(raw.astype(str), hide_index=True, width="stretch", height=260)
        st.markdown("**Cleaned data (first 100 rows)**")
        view = cleaned.head(100).copy()
        view["order_date"] = view["order_date"].dt.strftime("%Y-%m-%d")
        st.dataframe(view.rename(columns=COLUMN_TITLES), hide_index=True, width="stretch", height=260)
    with checks:
        if report.actions:
            st.markdown("**Problems found and what was done**")
            st.dataframe(pd.DataFrame(report.actions), hide_index=True, width="stretch")
        else:
            st.success("No problems found.", icon=":material/check_circle:")
        if report.unused_columns:
            st.info(f"Columns not used: {', '.join(report.unused_columns)}", icon=":material/info:")
        left, right = st.columns(2)
        left.markdown("**Missing or unreadable values before cleaning**")
        left.dataframe(pd.DataFrame(report.missing_before.items(), columns=["Column", "Missing"]),
                       hide_index=True, width="stretch")
        right.markdown("**Unusual values (kept)**")
        right.dataframe(pd.DataFrame(report.outliers.items(), columns=["Column", "Outliers"]),
                        hide_index=True, width="stretch")
        right.caption("Values far outside the usual range. They are kept because large orders can be genuine.")
    with statistics:
        st.markdown("**Before cleaning**")
        st.dataframe(report.statistics_before, width="stretch")
        st.markdown("**After cleaning**")
        st.dataframe(report.statistics_after, width="stretch")


def _show_import(cleaned: pd.DataFrame, report: CleaningReport, name: str) -> None:
    st.subheader("Import into the database")
    mode = st.radio("How should this file be imported?", ["add", "replace"], format_func={
        "add": "Add to the current data (orders with the same ID are updated)",
        "replace": "Replace all current data"}.get)
    confirmed = True
    if mode == "replace":
        confirmed = st.checkbox("I understand that all data now in the database will be deleted, "
                                "also staff and purchase records.")
    if st.button("Import data", type="primary", disabled=not confirmed):
        try:
            with st.spinner("Importing..."):
                rows = import_transactions(get_write_engine(), cleaned, name, mode, report.rows_removed)
        except SQLAlchemyError:
            st.error("The import failed and nothing was changed.", icon=":material/error:")
        else:
            st.session_state.pop("assistant_history", None)
            st.success(f"Imported {rows:,} order lines. All pages now use the new data.", icon=":material/check_circle:")


def _show_restore() -> None:
    with st.expander("Go back to the sample data"):
        st.markdown("This deletes **everything** you added, changed or imported, and loads the included sample data again.")
        sure = st.checkbox("Yes, delete my changes and load the sample data.")
        if st.button("Load the sample data", disabled=not (sure and RAW_DATA_FILE.exists()), icon=":material/restart_alt:"):
            try:
                with st.spinner("Loading about 121,000 order lines..."):
                    load_bundled_dataset(get_settings().database_url)
            except (SQLAlchemyError, OSError):
                st.error("The sample data could not be loaded.", icon=":material/error:")
            else:
                st.session_state.pop("assistant_history", None)
                st.success("The sample data is back.", icon=":material/check_circle:")


def render() -> None:
    page_header("Data Management", "Bring in a whole file of sales, or go back to the sample data.",
                "1. Choose a file.\n2. Read what was found and cleaned.\n3. Click **Import data**.\n\n"
                "To add or change just one customer, product or order, use the Add and Edit page.")
    with st.expander("File format and example files"):
        st.markdown(f"**Required columns:** {', '.join(COLUMN_TITLES[name] for name in REQUIRED_COLUMNS)}")
        st.markdown(f"**Optional columns:** "
                    f"{', '.join(title for name, title in COLUMN_TITLES.items() if name not in REQUIRED_COLUMNS)}")
        st.caption("Profit needs the Cost column (total cost of the order line). Without it, profit is shown as "
                   "not available. Use YYYY-MM-DD dates and a point as the decimal separator.")
        for label, name in (("Download a clean example", "sample_transactions.csv"),
                            ("Download an example with errors", "messy_transactions.csv")):
            path = SAMPLE_DIR / name
            if path.exists():
                st.download_button(label, path.read_bytes(), name, "text/csv")

    upload = st.file_uploader("ERP data file", type=["csv", "db", "sqlite", "sqlite3"])
    if upload is not None:
        content, table = upload.getvalue(), None
        try:
            if upload.name.lower().endswith(DATABASE_SUFFIXES):
                tables = _with_temporary_file(content, list_sqlite_tables)
                if not tables:
                    raise DataValidationError("This database has no tables.")
                table = st.selectbox("Table to import", tables)
            raw, cleaned, report = _prepare(content, table)
        except DataValidationError as error:
            st.error(str(error), icon=":material/error:")
        else:
            _show_report(raw, cleaned, report)
            st.download_button("Download cleaned data (CSV)", table_to_csv(cleaned.rename(columns=COLUMN_TITLES)),
                               f"clean_{hashlib.sha256(content).hexdigest()[:8]}.csv", "text/csv")
            _show_import(cleaned, report, upload.name)

    _show_restore()
    st.subheader("History of changes")
    try:
        history = queries.import_history(get_read_engine())
    except (SQLAlchemyError, ValueError):
        st.error("The database could not be opened. Check DATABASE_URL in the .env file.", icon=":material/error:")
        return
    if history.empty:
        st.caption("Nothing has been changed yet.")
    else:
        history["mode"] = history["mode"].map(HISTORY_NAMES)
        history["imported_at"] = history["imported_at"].dt.strftime("%Y-%m-%d %H:%M")
        show_table(history.rename(columns={
            "source_name": "What", "mode": "How", "rows_imported": "Rows saved",
            "rows_removed": "Rows removed", "imported_at": "When"}))
