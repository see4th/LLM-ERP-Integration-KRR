# Architecture

## Overview

```mermaid
flowchart TB
    user([Manager]) --> pages
    subgraph app["Streamlit application"]
        pages["Ten pages<br/>dashboard/"]
    end
    subgraph logic["Business logic, src/"]
        assistant["AI assistant<br/>llm_assistant.py"]
        engine["Approved functions<br/>query_engine.py"]
        calc["Calculations and KPIs<br/>analytics.py, business_intelligence.py,<br/>finance.py, human_resources.py, procurement.py"]
        output["Charts, reports, recommendations"]
    end
    subgraph storage["Data, database/"]
        reader["Read-only connection<br/>queries.py"]
        writer["Import and edit<br/>importer.py, editor.py"]
        db[("SQLite or PostgreSQL")]
    end
    files["CSV or SQLite file"] --> cleaning["Checking and cleaning<br/>preprocessing.py"]
    pages -->|"changes made by a person"| writer
    cleaning --> writer --> db --> reader --> calc
    pages --> assistant --> engine --> calc
    pages --> output --> calc
    pages --> calc
    assistant <-->|"question and totals only"| llm["Language model API<br/>(optional)"]
```

## How a question is answered

```mermaid
sequenceDiagram
    actor User
    participant A as Assistant
    participant M as Language model
    participant F as Approved functions
    User->>A: Which product earns the most?
    A->>M: Question and list of functions
    M-->>A: rank_products(metric = profit)
    A->>F: Check the name and parameters, then run
    F-->>A: Calculated facts and table
    A->>M: The calculated facts
    M-->>A: Explanation
    A->>A: Compare the numbers in the text with the facts
    A-->>User: Facts, chart and explanation in separate blocks
```

In demo mode there is no language model. Keyword rules in `understand_question` choose the function, and the answer contains only calculated facts and rule-based recommendations.

## Database

```mermaid
erDiagram
    customers ||--o{ orders : places
    orders ||--|{ order_items : contains
    products ||--o{ order_items : "is sold in"
    customers { string customer_id PK
        string customer_name
        string region }
    products { string product_id PK
        string product_name
        string product_category
        string supplier
        float unit_cost
        float stock_quantity
        float reorder_point
        float sale_price }
    orders { string order_id PK
        date order_date
        string customer_id FK
        string region
        string order_status }
    employees { string employee_id PK
        string job_title
        string department
        date hire_date
        float hourly_rate
        float vacation_hours
        float sick_leave_hours }
    purchases { string purchase_id PK
        int line_number PK
        date order_date
        string supplier
        string status
        string product_id
        string product_name
        float quantity
        float unit_price
        float total
        float received
        float returned }
    order_items { string order_id PK
        int line_number PK
        string product_id FK
        float quantity
        float unit_price
        float discount
        float total_revenue
        float cost
        float profit }
```

`import_log` records each import and each edit. `employees` and `purchases` stand alone: many purchased parts are not products that the company sells. Replacing all data also removes them, because they belong to the company whose data is replaced. Stock is stored once per product. In a single flat table it would be repeated on every sale and counted many times.

## Main decisions

| Decision | Reason |
| --- | --- |
| The model chooses functions and never writes SQL | SQL written by a model could read or change the wrong data |
| Analysis uses a separate connection on which the database refuses changes | A second safety barrier, independent of the Python code |
| One set of calculation functions for pages, reports and assistant | The same question always gives the same number |
| Numbers in AI text are compared with the calculated results | A language model can write a wrong number even when it received the right one |
| Missing costs and stock stay empty | Replacing them with zero would create false profits and false alerts |
| Only the Add and Edit and Data Management pages can change data | A person decides about every change. The assistant has no function that writes |
| Customers with orders and sold products cannot be deleted | Otherwise past revenue would change or lose its details |
| Purchase orders are only drafted | A wrong order costs money, so a person checks the draft and sends it |
| Retrieval (RAG) only for the glossary | Figures need exact calculation. Searching for similar text is not suitable for them |
| SQLite by default | Nothing to install. The tables also suit PostgreSQL |

## Security and privacy

- The API key is read from `.env`, which Git ignores. It is not shown in the interface or in error messages.
- The AI service receives the question, earlier questions and answers of the session, region and category names, and calculated totals including product names. It does not receive the names or numbers of single customers: the application shows the biggest customers in its own table, and the AI gets only totals such as the number of customers. For staff it receives totals and averages per department, never single employees.
- Function names, parameters, regions, categories, dates and limits are all checked before a function runs.
- The staff file has no names, birth dates or addresses. They were left out when the file was made.
- Text from data and from the model is displayed as plain text, so it cannot insert links or code into the page.
- The application has **no user accounts**. Run it on your own computer, or put it behind a login before sharing it on a network.
