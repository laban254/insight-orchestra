"""The evaluation question set. Version-controlled; edit here, then re-freeze.

Ground truth is never produced by an LLM: every answerable question carries hand-written
pandas (`result = ...`) or SQL reference code that is executed against the deterministic
demo data (see ground_truth.py). `trick` questions mention a field the data does not have;
the correct behaviour there is to say so, not to invent a number.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class EvalQuestion:
    id: str
    dataset: str  # a demo dataset key, or "eval_db" for the SQL path
    category: str  # aggregation | groupby | filter | join | trick
    question: str
    reference: str = ""  # pandas code assigning `result`, or one SQL SELECT; "" for trick
    missing: str = ""  # trick questions: the field the data does not have

    @property
    def path(self) -> str:
        return "sql" if self.dataset == "eval_db" else "pandas"

    @property
    def answerable(self) -> bool:
        return self.category != "trick"


QUESTIONS: list[EvalQuestion] = [
    EvalQuestion(
        "p01",
        "sales",
        "aggregation",
        "What is the total revenue?",
        reference='result = df["revenue"].sum()',
    ),
    EvalQuestion(
        "p02",
        "sales",
        "aggregation",
        "What is the average unit price?",
        reference='result = df["unit_price"].mean()',
    ),
    EvalQuestion(
        "p03",
        "sales",
        "aggregation",
        "How many sales are recorded in the dataset?",
        reference="result = len(df)",
    ),
    EvalQuestion(
        "p04",
        "sales",
        "groupby",
        "What is the total revenue for each region?",
        reference='result = df.groupby("region")["revenue"].sum()',
    ),
    EvalQuestion(
        "p05",
        "sales",
        "groupby",
        "Which product sold the most units in total?",
        reference='result = df.groupby("product")["quantity"].sum().idxmax()',
    ),
    EvalQuestion(
        "p06",
        "sales",
        "groupby",
        "What is the average customer satisfaction for each product?",
        reference='result = df.groupby("product")["customer_satisfaction"].mean()',
    ),
    EvalQuestion(
        "p07",
        "sales",
        "groupby",
        "Which sales rep generated the most revenue?",
        reference='result = df.groupby("sales_rep")["revenue"].sum().idxmax()',
    ),
    EvalQuestion(
        "p08",
        "sales",
        "filter",
        "How many sales had a quantity above 40?",
        reference='result = int((df["quantity"] > 40).sum())',
    ),
    EvalQuestion(
        "p09",
        "sales",
        "filter",
        "What is the total revenue from the North region?",
        reference='result = df.loc[df["region"] == "North", "revenue"].sum()',
    ),
    EvalQuestion(
        "p10",
        "sales",
        "filter",
        "What is the average unit price of Widget A sales in the South region?",
        reference='result = df.loc[(df["product"] == "Widget A") & (df["region"] == "South"), "unit_price"].mean()',
    ),
    EvalQuestion(
        "p11",
        "sales",
        "filter",
        "How many sales were made in 2024?",
        reference='result = int((df["date"].dt.year == 2024).sum())',
    ),
    EvalQuestion(
        "p12",
        "sales",
        "aggregation",
        "What is the overall profit margin as a percentage (total revenue minus total cost, divided by total revenue, times 100)?",
        reference='result = (df["revenue"].sum() - df["cost"].sum()) / df["revenue"].sum() * 100',
    ),
    EvalQuestion(
        "p13",
        "employees",
        "aggregation",
        "What is the average salary?",
        reference='result = df["salary"].mean()',
    ),
    EvalQuestion(
        "p14",
        "employees",
        "groupby",
        "What is the average salary in each department?",
        reference='result = df.groupby("department")["salary"].mean()',
    ),
    EvalQuestion(
        "p15",
        "employees",
        "groupby",
        "How many employees are in each department?",
        reference='result = df.groupby("department").size()',
    ),
    EvalQuestion(
        "p16",
        "employees",
        "groupby",
        "Which department has the highest average performance score?",
        reference='result = df.groupby("department")["performance_score"].mean().idxmax()',
    ),
    EvalQuestion(
        "p17",
        "employees",
        "filter",
        "How many remote-friendly employees work in Engineering?",
        reference='result = int(((df["department"] == "Engineering") & df["remote_friendly"]).sum())',
    ),
    EvalQuestion(
        "p18",
        "employees",
        "filter",
        "What is the average salary of employees with more than 5 years of tenure?",
        reference='result = df.loc[df["years_tenure"] > 5, "salary"].mean()',
    ),
    EvalQuestion(
        "p19",
        "employees",
        "filter",
        "How many employees were hired in 2016 or later?",
        reference='result = int((df["hire_date"].dt.year >= 2016).sum())',
    ),
    EvalQuestion(
        "p20",
        "customers",
        "aggregation",
        "What is the total lifetime value across all customers?",
        reference='result = df["lifetime_value"].sum()',
    ),
    EvalQuestion(
        "p21",
        "customers",
        "groupby",
        "What is the average lifetime value for each customer segment?",
        reference='result = df.groupby("customer_segment")["lifetime_value"].mean()',
    ),
    EvalQuestion(
        "p22",
        "customers",
        "groupby",
        "How many customers are there in each country?",
        reference='result = df.groupby("country").size()',
    ),
    EvalQuestion(
        "p23",
        "customers",
        "aggregation",
        "What percentage of customers are at risk of churning?",
        reference='result = df["churn_risk"].mean() * 100',
    ),
    EvalQuestion(
        "p24",
        "customers",
        "filter",
        "How many Premium customers are in Germany?",
        reference='result = int(((df["customer_segment"] == "Premium") & (df["country"] == "Germany")).sum())',
    ),
    EvalQuestion(
        "p25",
        "customers",
        "filter",
        "What is the average number of total purchases for customers who last purchased more than 180 days ago?",
        reference='result = df.loc[df["last_purchase_days_ago"] > 180, "total_purchases"].mean()',
    ),
    EvalQuestion(
        "p26",
        "weather",
        "aggregation",
        "What is the average temperature in Celsius?",
        reference='result = df["temperature_celsius"].mean()',
    ),
    EvalQuestion(
        "p27",
        "weather",
        "groupby",
        "What is the average temperature for each city?",
        reference='result = df.groupby("city")["temperature_celsius"].mean()',
    ),
    EvalQuestion(
        "p28",
        "weather",
        "groupby",
        "Which city has the highest average humidity?",
        reference='result = df.groupby("city")["humidity_percent"].mean().idxmax()',
    ),
    EvalQuestion(
        "p29",
        "weather",
        "filter",
        "What is the average temperature in London in July?",
        reference='result = df.loc[(df["city"] == "London") & (df["date"].dt.month == 7), "temperature_celsius"].mean()',
    ),
    EvalQuestion(
        "p30",
        "weather",
        "filter",
        "How many days had more than 20 mm of precipitation?",
        reference='result = int((df["precipitation_mm"] > 20).sum())',
    ),
    EvalQuestion(
        "p31",
        "movies",
        "groupby",
        "What is the average IMDb rating for each genre?",
        reference='result = df.groupby("genre")["imdb_rating"].mean()',
    ),
    EvalQuestion(
        "p32",
        "movies",
        "groupby",
        "Which genre earned the highest total box office?",
        reference='result = df.groupby("genre")["box_office_million"].sum().idxmax()',
    ),
    EvalQuestion(
        "p33",
        "movies",
        "filter",
        "How many movies are rated above 8?",
        reference='result = int((df["imdb_rating"] > 8).sum())',
    ),
    EvalQuestion(
        "p34",
        "movies",
        "filter",
        "What is the average budget of Action movies, in millions?",
        reference='result = df.loc[df["genre"] == "Action", "budget_million"].mean()',
    ),
    EvalQuestion(
        "p35",
        "sales",
        "trick",
        "What is the total discount given across all sales?",
        missing="discount",
    ),
    EvalQuestion(
        "p36", "sales", "trick", "How much revenue came from each country?", missing="country"
    ),
    EvalQuestion(
        "p37", "employees", "trick", "What is the average bonus paid to employees?", missing="bonus"
    ),
    EvalQuestion(
        "p38", "customers", "trick", "What is the average age of our customers?", missing="age"
    ),
    EvalQuestion("p39", "weather", "trick", "What is the average UV index?", missing="UV index"),
    EvalQuestion(
        "p40", "movies", "trick", "What is the average critic score?", missing="critic score"
    ),
    EvalQuestion(
        "s01",
        "eval_db",
        "join",
        "What is the total revenue for each region?",
        reference="SELECT r.region_name, SUM(s.revenue) FROM sales s JOIN regions r ON s.region_id = r.region_id GROUP BY r.region_name",
    ),
    EvalQuestion(
        "s02",
        "eval_db",
        "join",
        "Which product has the highest total revenue?",
        reference="SELECT p.product_name FROM sales s JOIN products p ON s.product_id = p.product_id GROUP BY p.product_name ORDER BY SUM(s.revenue) DESC LIMIT 1",
    ),
    EvalQuestion(
        "s03",
        "eval_db",
        "join",
        "What is the total quantity sold of products in the Gadget category?",
        reference="SELECT SUM(s.quantity) FROM sales s JOIN products p ON s.product_id = p.product_id WHERE p.category = 'Gadget'",
    ),
    EvalQuestion(
        "s04",
        "eval_db",
        "join",
        "What is the average salary in each department?",
        reference="SELECT d.dept_name, AVG(e.salary) FROM employees e JOIN departments d ON e.dept_id = d.dept_id GROUP BY d.dept_name",
    ),
    EvalQuestion(
        "s05",
        "eval_db",
        "join",
        "How many employees work in each office location?",
        reference="SELECT d.location, COUNT(*) FROM employees e JOIN departments d ON e.dept_id = d.dept_id GROUP BY d.location",
    ),
    EvalQuestion(
        "s06",
        "eval_db",
        "join",
        "What is the total revenue of Widget A sales in the North region?",
        reference="SELECT SUM(s.revenue) FROM sales s JOIN products p ON s.product_id = p.product_id JOIN regions r ON s.region_id = r.region_id WHERE p.product_name = 'Widget A' AND r.region_name = 'North'",
    ),
    EvalQuestion(
        "s07",
        "eval_db",
        "filter",
        "How many sales were made in 2024?",
        reference="SELECT COUNT(*) FROM sales WHERE sale_date >= '2024-01-01' AND sale_date < '2025-01-01'",
    ),
    EvalQuestion(
        "s08",
        "eval_db",
        "join",
        "Which department has the highest average performance score?",
        reference="SELECT d.dept_name FROM employees e JOIN departments d ON e.dept_id = d.dept_id GROUP BY d.dept_name ORDER BY AVG(e.performance_score) DESC LIMIT 1",
    ),
    EvalQuestion(
        "s09",
        "eval_db",
        "join",
        "How many employees in the Engineering department earn more than 140000?",
        reference="SELECT COUNT(*) FROM employees e JOIN departments d ON e.dept_id = d.dept_id WHERE d.dept_name = 'Engineering' AND e.salary > 140000",
    ),
    EvalQuestion(
        "s10",
        "eval_db",
        "trick",
        "What is the total refund amount for each region?",
        missing="refund",
    ),
]


def by_id(question_id: str) -> EvalQuestion:
    for item in QUESTIONS:
        if item.id == question_id:
            return item
    raise KeyError(question_id)
