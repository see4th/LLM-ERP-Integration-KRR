# Dataset

**This is sample data about a fictional company. It is not data from a real business.**

| | |
| --- | --- |
| Source | [AdventureWorks OLTP sample](https://github.com/microsoft/sql-server-samples/tree/master/samples/databases/adventure-works/oltp-install-script), made by Microsoft for its database products |
| Licence | MIT, see [ADVENTUREWORKS_LICENSE.txt](ADVENTUREWORKS_LICENSE.txt) |
| Content | 121,317 order lines from 31,465 orders, 266 products, 10 regions |
| Period | 30 May 2022 to 29 June 2025 |

Real public datasets were considered first. They were not used because the ones examined did not show cost, stock and supplier fields, which the profit and inventory pages need.

## Files

| File | Content |
| --- | --- |
| `raw/erp_transactions.csv` | The full dataset, built by `scripts/build_dataset.py` |
| `sample/sample_transactions.csv` | Every 60th order, for tests and trying the upload |
| `sample/messy_transactions.csv` | 120 rows with **errors added on purpose** and 3 duplicates, to demonstrate cleaning |
| `processed/` | The cleaned file and the database. Created on your computer and not stored in Git |
| `glossary.json` | Definitions of business terms used by the assistant |

## Columns

| Column | Meaning | From AdventureWorks |
| --- | --- | --- |
| Order ID | Order number | `SalesOrderHeader` |
| Order Date | Day of the order | `SalesOrderHeader` |
| Customer ID | Customer number, no names | `SalesOrderHeader` |
| Product ID, Product Name | Product | `Product` |
| Product Category | Bikes, Components, Clothing or Accessories | `ProductCategory` |
| Quantity | Units on this order line | `SalesOrderDetail` |
| Unit Price | Price of one unit before discount, in US dollars | `SalesOrderDetail` |
| Discount | Share between 0 and 1 | `SalesOrderDetail` |
| Total Revenue | Calculated: quantity x unit price x (1 - discount) | |
| Cost | Calculated: quantity x unit cost on the order date | `ProductCostHistory` |
| Profit | Calculated: total revenue - cost | |
| Stock Quantity | Current units, added up over all warehouse locations | `ProductInventory` |
| Reorder Point | Stock level at which to order again | `Product` |
| Supplier | Vendor with the lowest ID when there are several | `Vendor` |
| Region | Sales territory | `SalesTerritory` |
| Order Status | Name of the status code | `SalesOrderHeader` |

## Known limits

- **Every order is "Shipped"**, so comparing order statuses shows nothing for this dataset.
- **Only 76 of 266 products have a supplier.** The others are shown as "Unknown".
- **56 products have no stock record.** They are shown as "No stock record" and not as zero.
- **The large orders stop in May 2025.** Revenue falls by 63% in May and by 98% in June 2025. The dataset gives no reason, so do not read this as a business failure.
- **64 order lines have no matching cost period.** They use the product's standard cost.
- **Stock is one current figure.** There is no stock history.
