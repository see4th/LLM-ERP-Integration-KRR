# ERP Business Assistant

**LLM Integration into ERP Systems: An Intelligent Business Analytics and Decision Support Assistant**

A web application that turns ERP data (sales, stock, finance, staff and purchases) into dashboards, reports and answers to questions written in everyday language.

![Overview page](docs/images/overview.png)

## The idea in simple words

Imagine a big bicycle shop. Every sale is written in a giant notebook with more than 120,000 lines. The answers are in there, such as which bike sells best or what is nearly sold out, but nobody wants to read the whole notebook.

This project is like a clever helper for that shop:

1. It **cleans** the notebook, because people make mistakes when they write.
2. It **adds things up** and draws charts.
3. You can **ask it a question**, like "Which product makes the most money?"
4. It **answers with real numbers** and suggests what to do next.

An AI like ChatGPT is good with words but can get numbers wrong. So here the AI is not allowed to calculate. It understands your question and picks the right calculator. The computer does the sum, and the AI explains the result.

A company's giant notebook is called an **ERP system**. An AI that works with language is called an **LLM**. Connecting the two is the project.

## What the project does, step by step

| | In this project |
| --- | --- |
| **Input: ERP data** | Sales, inventory, finance, human resources and purchase orders. Each has its own page |
| **Input: questions** | Written in everyday language, for example "Who are our biggest suppliers?" |
| **Output: insights** | Key figures and charts on every page |
| **Output: automated reports** | A PDF or CSV report with one click |
| **Output: recommendations** | Advice from business rules, always with the evidence |
| **Output: answers in everyday language** | The assistant shows calculated facts, and the LLM explains them |
| **Automated routine** | Drafts of purchase orders for products that are low on stock. A person checks and sends them |

## Start it (Windows)

You need [Python](https://www.python.org/downloads/) 3.12 or 3.13.

**Easy way:** double-click `start.bat`. The first start takes a few minutes. Your browser then opens the application.

**By hand**, in PowerShell in the project folder:

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python scripts\setup_database.py
.venv\Scripts\python -m streamlit run app.py
```

If the browser does not open, go to <http://localhost:8510>. Press `Ctrl+C` to stop.

## Use it

| Page | What you can do |
| --- | --- |
| Overview | See revenue, profit, orders and the latest transactions |
| Sales Analytics | Compare months, products, categories and regions |
| Inventory Management | See stock and which products to reorder |
| Finance | See what is left after product costs and salaries |
| Human Resources | See staff, pay and leave per department |
| Procurement | See purchases and suppliers, and get drafts of the next purchase orders |
| AI Business Assistant | Ask questions, or click an example |
| Reports | Export a report as PDF or CSV |
| Add and Edit | Add, change or delete customers, products and orders, and correct the stock |
| Data Management | Import a CSV or SQLite file, see the history of changes, or go back to the sample data |

Every page has a **Help** button that explains it in simple words. The filters on the left limit the Overview, Sales and Reports pages to a period, region or category.

### Change your data

Only a person can change data, on the last two pages. The AI assistant can only read.

- A new order is calculated by the application and its units are taken out of the stock. If there is not enough stock, it says so and saves nothing.
- A customer can be in any region. Algeria and the other Arab countries are in the list, and you can type a new one. A region appears in the charts after its first order.
- When you cancel or delete an order, its units go back into the stock.
- A customer with orders and a product that was sold cannot be deleted, because the sales history needs them.
- To undo everything, open Data Management and choose **Go back to the sample data**.

### Demo mode and AI mode

Without an API key, the application runs in **demo mode**. It needs no account and no internet. Simple rules understand your question and the numbers are fully calculated, but no AI writes text.

For **AI mode**, copy `.env.example` to `.env`, fill in `LLM_API_KEY` and `LLM_MODEL` from any provider with an OpenAI-compatible API, and restart. Set `LLM_BASE_URL` when the provider is not OpenAI. The file contains an example for Google Gemini, which was used to test this project. Free keys allow only a few questions per minute. When the limit is reached, the application answers in demo mode and says so. The provider may charge for questions and may use what you send, so do not use a free key with real company data. Never commit `.env`.

## What each part does

| Part | Job |
| --- | --- |
| `app.py` | Starts the application and the menu |
| `config/settings.py` | Reads the settings from `.env` |
| `data/` | The dataset, examples and the glossary |
| `database/` | Tables, file import, editing (`editor.py`) and read-only queries |
| `src/schema.py` | The list of columns that all parts share |
| `src/preprocessing.py` | Checks and cleans files |
| `src/analytics.py` | Calculates sales by month, product, category and region |
| `src/business_intelligence.py` | Calculates the KPIs and the stock status |
| `src/finance.py`, `src/human_resources.py`, `src/procurement.py` | Calculate the result after salaries, the staff figures, and the purchases with the order drafts |
| `src/company_records.py` | Reads the staff and purchase files |
| `src/eda.py` | Draws the charts |
| `src/query_engine.py` | Understands questions and runs approved calculations |
| `src/llm_assistant.py`, `src/prompt_engineering.py` | Talk to the AI service and check its numbers |
| `src/glossary.py` | Finds definitions of business terms |
| `src/recommendations.py` | Suggests actions, with the evidence |
| `src/report_generator.py` | Creates PDF and CSV reports |
| `dashboard/` | The ten pages |
| `tests/`, `evaluation/` | Check that everything works and that the numbers are right |
| `notebooks/` | Step-by-step exploration of the data |

## Test it

```powershell
.venv\Scripts\python -m pytest
.venv\Scripts\python evaluation\run_evaluation.py
```

The tests use a fake AI service, so they cost nothing. The evaluation compares 26 answers with values calculated separately from the raw files. Add `--ai` to test the real AI service.

## Data

The data is Microsoft's **AdventureWorks sample about a fictional company**, not real business data. See [data/README.md](data/README.md) for the source, licence and limits.

## More documentation

- [Architecture](docs/architecture.md)
- [Methodology and evaluation](docs/methodology.md)
- [Demonstration guide](docs/demo_guide.md)

<details>
<summary>Screenshots of all pages</summary>

![Sales Analytics](docs/images/sales.png)
![Inventory Management](docs/images/inventory.png)
![Finance](docs/images/finance.png)
![Human Resources](docs/images/human_resources.png)
![Procurement](docs/images/procurement.png)
![AI Business Assistant](docs/images/assistant.png)
![Reports](docs/images/reports.png)
![Add and Edit](docs/images/edit_data.png)
![Data Management](docs/images/data_management.png)

</details>
