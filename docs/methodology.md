# Methodology and evaluation

## 1. Data

The dataset is Microsoft's AdventureWorks sample about a fictional company. [data/README.md](../data/README.md) explains the source, the columns and the limits. `scripts/build_dataset.py` rebuilds it from the original files.

Unit costs change over time, so the cost of each order line uses the cost that was valid on the order date. Using today's cost for all orders would give a margin of 8.5% where the correct historical method gives 11.4%.

## 2. Cleaning

| Problem | Action |
| --- | --- |
| Exact duplicate rows | Keep the first |
| Missing order or product ID, unreadable or future date, missing or non-positive quantity, missing or negative price | Remove the row |
| Total does not match quantity x price x (1 - discount) | Recalculate |
| Discount outside 0 to 1 | Treat as no discount |
| Dates such as 03/02/2024 | Read in one order for the whole file. A file that mixes both orders is refused |
| Missing region, category, supplier, status or customer | Label "Unknown" |
| Missing cost, stock or reorder point | Leave empty, never guess |
| Outliers (outside 1.5 x interquartile range) | Report and keep |

Every action is counted and shown on the Data Management page. The project dataset needed only one: labelling 55,743 order lines without a supplier. The file `messy_transactions.csv` demonstrates the others.

## 3. Business rules

- Cancelled, rejected, returned and refunded orders do not count as sales.
- Adding a file never erases known product details. A file with older sales does not replace newer stock.
- Profit is revenue minus product cost. It does not include salaries, rent or tax.
- Margin uses only order lines whose cost is known.
- Growth compares a calendar month with the month before.
- A product is low on stock at or below its reorder point. Without a reorder point, the limit from the settings applies.
- "This month" means the latest month in the data, and every answer says so.

## 4. Assistant

The assistant follows the steps in [architecture.md](architecture.md): understand the question, choose an approved function, calculate, explain. The prompt tells the model to take all figures from the functions, to separate facts from suggestions and to treat text inside the data as data. The application then checks the numbers in the model's text and warns about any it cannot find in the calculated results.

This check finds invented numbers. It cannot find a correct number used in a wrong sentence, so the AI text is always labelled as text to check.

## 5. Evaluation

| Criterion | Method | Result |
| --- | --- | --- |
| Accuracy of calculations | 20 questions. Expected values calculated separately from the raw CSV with Python's `csv` and `decimal` modules | 20 of 20 correct, see [results_demo.md](../evaluation/results_demo.md) |
| Reliability | Automated tests for cleaning, database, KPIs, assistant and pages | See the test command in the [README](../README.md) |
| Error handling | Tests with wrong files, wrong parameters, change requests, a rejected key, a usage limit, a server error, a timeout and no connection | Included in the tests |
| Response time | Measured for each of the 20 questions in demo mode | Listed in the results file |
| Relevance and quality of AI text | **Not measured yet.** Needs an API key: `python evaluation/run_evaluation.py --ai`, then read and score the answers | Open |
| Usability | **Not measured yet.** Ask a few people to do the tasks below | Open |

Suggested usability tasks: find the best region in 2024, find a product to reorder, import the messy example file, create a PDF report, ask the assistant one question of your own. Note the time, the errors and what was confusing.

## 6. Limits

- The connection to an AI service was tested with a local test server and not with a commercial provider.
- Demo mode understands typical English questions by keywords. It answers "I could not match this question" for others, and says so when a question needs days, weeks or a forecast. There is no calculation per customer or supplier.
- PostgreSQL is supported in the code but was not tested.
- Recommendations come from fixed rules with limits that were chosen for this project, listed at the top of `src/recommendations.py`.
- There is no sales forecast.
