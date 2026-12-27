"""Clean the bundled dataset and load it into the database.

Run from the project folder:  python scripts/setup_database.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config.settings import PROCESSED_DIR, RAW_DATA_FILE, load_settings  # noqa: E402
from database.connection import create_write_engine  # noqa: E402
from database.importer import import_transactions  # noqa: E402
from src.preprocessing import CleaningReport, clean, read_csv  # noqa: E402
from src.schema import COLUMN_TITLES  # noqa: E402


def load_bundled_dataset(database_url: str) -> CleaningReport:
    """Clean the bundled CSV, save the clean copy and replace the database content."""
    data, report = clean(read_csv(RAW_DATA_FILE))
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    data.rename(columns=COLUMN_TITLES).to_csv(PROCESSED_DIR / "clean_transactions.csv", index=False)
    engine = create_write_engine(database_url)
    try:
        import_transactions(engine, data, RAW_DATA_FILE.name, "replace", report.rows_removed)
    finally:
        engine.dispose()
    return report


if __name__ == "__main__":
    result = load_bundled_dataset(load_settings().database_url)
    print(f"Imported {result.rows_after:,} order lines. Removed {result.rows_removed:,}.")
    for action in result.actions:
        print(f"  {action['Issue']}: {action['Rows']:,} rows. {action['Action']}.")
