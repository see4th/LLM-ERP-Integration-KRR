"""Build the files in data/raw from Microsoft's AdventureWorks sample data.

AdventureWorks describes a FICTIONAL bicycle company. It is sample data, not the
records of a real business. Source files (MIT licence):
https://github.com/microsoft/sql-server-samples/tree/master/samples/databases/adventure-works/oltp-install-script

Run from the project folder:  python scripts/build_dataset.py
"""

from __future__ import annotations

import io
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config.settings import EMPLOYEES_FILE, PURCHASES_FILE, RAW_DATA_FILE, SAMPLE_DIR  # noqa: E402
from src.company_records import EMPLOYEE_COLUMNS, PURCHASE_COLUMNS  # noqa: E402
from src.schema import COLUMN_TITLES, COLUMNS  # noqa: E402

SOURCE_URL = (
    "https://raw.githubusercontent.com/microsoft/sql-server-samples/master/"
    "samples/databases/adventure-works/oltp-install-script/"
)

# The source files have no header row: {file: {column position: name}}
SOURCE_FILES = {
    "SalesOrderHeader.csv": {0: "order_id", 2: "order_date", 5: "status", 10: "customer_id", 12: "territory_id"},
    "SalesOrderDetail.csv": {0: "order_id", 1: "line_id", 3: "quantity", 4: "product_id", 6: "unit_price", 7: "discount"},
    "Product.csv": {0: "product_id", 1: "product_name", 7: "reorder_point", 8: "standard_cost", 18: "subcategory_id"},
    "ProductCostHistory.csv": {0: "product_id", 1: "cost_start", 2: "cost_end", 3: "historic_cost"},
    "ProductInventory.csv": {0: "product_id", 4: "stock_quantity"},
    "ProductVendor.csv": {0: "product_id", 1: "vendor_id"},
    "Vendor.csv": {0: "vendor_id", 2: "supplier"},
    "ProductSubcategory.csv": {0: "subcategory_id", 1: "category_id"},
    "ProductCategory.csv": {0: "category_id", 1: "product_category"},
    "SalesTerritory.csv": {0: "territory_id", 1: "region"},
    # Names, birth dates and other private columns of the employees are left out on purpose.
    "Employee.csv": {0: "employee_id", 5: "job_title", 9: "hire_date", 11: "vacation_hours", 12: "sick_leave_hours"},
    "Department.csv": {0: "department_id", 1: "department"},
    "EmployeeDepartmentHistory.csv": {0: "employee_id", 1: "department_id", 4: "end_date"},
    "EmployeePayHistory.csv": {0: "employee_id", 1: "change_date", 2: "hourly_rate"},
    "PurchaseOrderHeader.csv": {0: "purchase_id", 2: "status", 4: "vendor_id", 6: "order_date"},
    "PurchaseOrderDetail.csv": {0: "purchase_id", 1: "line_number", 3: "quantity", 4: "product_id",
                                5: "unit_price", 6: "total", 7: "received", 8: "returned"},
}

# Status codes as documented in the AdventureWorks install script.
STATUS_NAMES = {1: "In process", 2: "Approved", 3: "Backordered", 4: "Rejected", 5: "Shipped", 6: "Cancelled"}
PURCHASE_STATUS_NAMES = {1: "Pending", 2: "Approved", 3: "Rejected", 4: "Complete"}


def download(name: str) -> tuple[str, pd.DataFrame]:
    """Download one source file and return only the columns this project needs."""
    with urllib.request.urlopen(SOURCE_URL + name, timeout=60) as response:
        content = response.read()
    is_utf16 = content[:2] in (b"\xff\xfe", b"\xfe\xff")
    text = content.decode("utf-16" if is_utf16 else "utf-8-sig", errors="replace")
    columns = SOURCE_FILES[name]
    frame = pd.read_csv(io.StringIO(text), sep="\t", header=None, usecols=list(columns), quoting=3)
    return name.removesuffix(".csv"), frame.rename(columns=columns)


def unit_costs(lines: pd.DataFrame, history: pd.DataFrame, products: pd.DataFrame) -> pd.Series:
    """Return each line's unit cost in force on the order date.

    Lines outside every recorded cost period use the product's standard cost.
    """
    history = history.assign(
        cost_start=pd.to_datetime(history["cost_start"]).dt.normalize(),
        cost_end=pd.to_datetime(history["cost_end"]).dt.normalize().fillna(pd.Timestamp("2100-01-01")),
    )
    matched = lines[["line_id", "product_id", "order_date"]].merge(history, on="product_id")
    in_force = matched["order_date"].between(matched["cost_start"], matched["cost_end"])
    costs = matched[in_force].drop_duplicates("line_id").set_index("line_id")["historic_cost"]
    standard = products.set_index("product_id")["standard_cost"]
    return lines["line_id"].map(costs).fillna(lines["product_id"].map(standard))


def build(sources: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Join the source tables into one row per order line."""
    products = (
        sources["Product"]
        .merge(sources["ProductSubcategory"], on="subcategory_id", how="left")
        .merge(sources["ProductCategory"], on="category_id", how="left")
    )
    stock = sources["ProductInventory"].groupby("product_id", as_index=False)["stock_quantity"].sum()
    # A product can have several vendors; the lowest vendor ID is used so the result is repeatable.
    vendors = (
        sources["ProductVendor"].merge(sources["Vendor"], on="vendor_id")
        .sort_values("vendor_id").drop_duplicates("product_id")[["product_id", "supplier"]]
    )
    products = products.merge(stock, on="product_id", how="left").merge(vendors, on="product_id", how="left")

    lines = (
        sources["SalesOrderDetail"]
        .merge(sources["SalesOrderHeader"], on="order_id", validate="many_to_one")
        .merge(sources["SalesTerritory"], on="territory_id", how="left")
    )
    lines["order_date"] = pd.to_datetime(lines["order_date"]).dt.normalize()
    lines["unit_cost"] = unit_costs(lines, sources["ProductCostHistory"], products)
    lines = lines.merge(products, on="product_id", how="left", validate="many_to_one")

    net_price = lines["unit_price"] * (1 - lines["discount"])
    lines["total_revenue"] = (lines["quantity"] * net_price).round(2)
    lines["cost"] = (lines["quantity"] * lines["unit_cost"]).round(2)
    lines["profit"] = (lines["total_revenue"] - lines["cost"]).round(2)
    lines["order_status"] = lines["status"].map(STATUS_NAMES)
    lines["stock_quantity"] = lines["stock_quantity"].astype("Int64")
    lines["order_date"] = lines["order_date"].dt.strftime("%Y-%m-%d")
    return lines.sort_values(["order_id", "line_id"])[COLUMNS].reset_index(drop=True)


def build_employees(sources: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Return one row per employee with the current department and hourly rate."""
    history = sources["EmployeeDepartmentHistory"]
    current = history[history["end_date"].isna()].merge(sources["Department"], on="department_id")
    pay = sources["EmployeePayHistory"].sort_values("change_date").drop_duplicates("employee_id", keep="last")
    return (sources["Employee"].merge(current, on="employee_id", validate="one_to_one")
            .merge(pay, on="employee_id", validate="one_to_one")[EMPLOYEE_COLUMNS])


def build_purchases(sources: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Return one row per purchase order line with its supplier and product name."""
    lines = (sources["PurchaseOrderDetail"].merge(sources["PurchaseOrderHeader"], on="purchase_id")
             .merge(sources["Vendor"], on="vendor_id")
             .merge(sources["Product"][["product_id", "product_name"]], on="product_id"))
    lines["status"] = lines["status"].map(PURCHASE_STATUS_NAMES)
    lines["order_date"] = lines["order_date"].str[:10]
    lines["total"] = lines["total"].round(2)
    return lines.sort_values(["purchase_id", "line_number"])[PURCHASE_COLUMNS]


def make_messy(sample: pd.DataFrame) -> pd.DataFrame:
    """Damage a copy of the sample on purpose, to demonstrate the cleaning step."""
    messy = sample.astype(object).copy()
    messy.loc[3, "order_date"] = "not a date"
    messy.loc[8, "quantity"] = "three"
    messy.loc[12, "product_category"] = None
    messy.loc[15, "region"] = None
    messy.loc[20, "total_revenue"] = 999999.0
    messy.loc[25, "quantity"] = -2
    messy.loc[30, "product_id"] = None
    messy.loc[35, "region"] = f"  {messy.loc[35, 'region']} "
    messy.loc[40, "order_date"] = "2199-01-01"
    return pd.concat([messy, messy.iloc[[50, 51, 52]]], ignore_index=True)


def main() -> None:
    """Download, build and save the datasets and the two small samples."""
    print("Downloading the AdventureWorks source files (about 25 MB)...")
    with ThreadPoolExecutor(max_workers=5) as pool:
        sources = dict(pool.map(download, SOURCE_FILES))
    dataset = build(sources)
    RAW_DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
    SAMPLE_DIR.mkdir(parents=True, exist_ok=True)
    dataset.rename(columns=COLUMN_TITLES).to_csv(RAW_DATA_FILE, index=False)

    for frame, path in ((build_employees(sources), EMPLOYEES_FILE), (build_purchases(sources), PURCHASES_FILE)):
        frame.to_csv(path, index=False)
        print(f"Saved {len(frame):,} rows to {path}")

    # Every 60th order keeps the sample small while covering all years and regions.
    chosen = dataset["order_id"].drop_duplicates().iloc[::60]
    sample = dataset[dataset["order_id"].isin(chosen)].reset_index(drop=True)
    sample.rename(columns=COLUMN_TITLES).to_csv(SAMPLE_DIR / "sample_transactions.csv", index=False)
    make_messy(sample.head(120)).rename(columns=COLUMN_TITLES).to_csv(
        SAMPLE_DIR / "messy_transactions.csv", index=False)
    print(f"Saved {len(dataset):,} order lines from {dataset['order_id'].nunique():,} orders to {RAW_DATA_FILE}")


if __name__ == "__main__":
    main()
