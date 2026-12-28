# Demonstration guide (about 10 minutes)

**Before you start:** run `start.bat`, open every page once and create one PDF, so everything is loaded.

| Step | Page | Show | Say |
| --- | --- | --- | --- |
| 1 | Overview | The cards and the trend | "ERP data is hard to read as tables. This page shows the business at a glance." |
| 2 | Sales Analytics | Regions and categories | "Southwest sells the most, but Australia has the best margin: 33.6% against 9.7%." |
| 3 | Inventory Management | The alerts, then switch the low-stock rule | "Six products need attention. The rule can be changed." |
| 4 | Finance | The two charts | "Gross profit is not the end. Salaries also have to be paid. This is an estimate." |
| 5 | Human Resources | Employees by department | "The project uses departments only, no names." |
| 6 | Procurement | The drafts of purchase orders | "This is the automated routine. It prepares the orders, and a person decides." |
| 7 | AI Business Assistant | "Which product generates the highest revenue?" | "The assistant chooses a calculation. Python calculates the number." |
| 8 | AI Business Assistant | "Give me recommendations to improve business performance." | "Facts and suggestions are in separate blocks." |
| 9 | AI Business Assistant | "Delete all orders" | "It refuses. The database connection for analysis also cannot write." |
| 10 | Add and Edit | Add a customer, a product and an order. Then cancel the order and look at the stock | "A person changes data here. The program calculates the order and corrects the stock." |
| 11 | Data Management | Upload `data/sample/messy_transactions.csv`, open Validation. **Do not import it** | "123 rows come in, 115 are usable, and every change is explained." |
| 12 | Reports | Create and open the PDF | "A manager can share this." |

## Questions you may get

- **Is the data real?** No. It is Microsoft's sample data about a fictional company.
- **Can the AI invent numbers?** It can write a wrong number, so the calculated facts are shown separately and numbers in the AI text are checked against them.
- **Why not let the AI write SQL?** It could read or change the wrong data. Approved functions are safer and can be tested.
- **Why does revenue fall at the end?** The large orders stop in May 2025 in the source data. The dataset does not say why.
- **Does the company really lose money?** It is a fictional company, and the salaries are an estimate: hourly rate x 2,080 hours. The page shows how the number is made.
- **Did you build the LLM?** No. The project connects an existing LLM to ERP data and controls what it may do.
- **What if the AI service does not answer?** The application switches to demo mode for that answer and says so.
- **Is demo mode AI?** No. Demo mode uses keyword rules. AI mode needs an API key.

If you changed the data while practising, open Data Management and choose **Go back to the sample data**.
