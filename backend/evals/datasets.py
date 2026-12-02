"""Data the evaluation runs against.

* The five bundled demo datasets (deterministic, seeded) for the pandas path.
* A small SQLite database built from the same demo data for the SQL path, so the
  questions can need real JOINs.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pandas as pd
from app.utils.demo_data import DEMO_DATASETS, get_demo_dataset

# Departments are hand-assigned a location so the SQL path has a lookup table to join.
DEPARTMENT_LOCATIONS = {
    "Engineering": "Nairobi",
    "Finance": "Nairobi",
    "HR": "Kisumu",
    "Marketing": "Mombasa",
    "Sales": "Mombasa",
}

SQL_DATASET = "eval_db"


def load_dataset(name: str) -> pd.DataFrame:
    """Load a bundled demo dataset. Unlike get_demo_dataset, unknown names raise."""
    if name not in DEMO_DATASETS:
        raise KeyError(f"unknown demo dataset: {name!r}")
    df, _ = get_demo_dataset(name)
    return df


def build_eval_db(path: str | Path) -> Path:
    """Create the SQLite database used by the SQL questions and return its path.

    Tables: regions, products, sales (-> regions, products), departments,
    employees (-> departments). Built from the demo data, so it is deterministic.
    """
    path = Path(path)
    if path.exists():
        path.unlink()

    sales = load_dataset("sales")
    emp = load_dataset("employees")

    regions = pd.DataFrame({"region_name": sorted(sales["region"].unique())})
    regions.insert(0, "region_id", range(1, len(regions) + 1))

    names = sorted(sales["product"].unique())
    products = pd.DataFrame(
        {"product_name": names, "category": [n.split()[0] for n in names]},
    )
    products.insert(0, "product_id", range(1, len(products) + 1))

    fact = sales.copy()
    fact["region_id"] = fact["region"].map(
        dict(zip(regions.region_name, regions.region_id, strict=False))
    )
    fact["product_id"] = fact["product"].map(
        dict(zip(products.product_name, products.product_id, strict=False))
    )
    fact["sale_date"] = fact["date"].dt.strftime("%Y-%m-%d")
    fact = fact.reset_index(drop=True)
    fact.insert(0, "sale_id", range(1, len(fact) + 1))
    fact = fact[
        [
            "sale_id",
            "sale_date",
            "region_id",
            "product_id",
            "sales_rep",
            "quantity",
            "unit_price",
            "customer_satisfaction",
            "revenue",
            "cost",
        ]
    ]

    departments = pd.DataFrame({"dept_name": sorted(DEPARTMENT_LOCATIONS)})
    departments.insert(0, "dept_id", range(1, len(departments) + 1))
    departments["location"] = departments["dept_name"].map(DEPARTMENT_LOCATIONS)

    employees = emp.copy()
    employees["dept_id"] = employees["department"].map(
        dict(zip(departments.dept_name, departments.dept_id, strict=False))
    )
    employees["hire_date"] = employees["hire_date"].dt.strftime("%Y-%m-%d")
    employees["promotion_eligible"] = employees["promotion_eligible"].astype(int)
    employees = employees[
        [
            "employee_id",
            "name",
            "dept_id",
            "salary",
            "hire_date",
            "performance_score",
            "years_tenure",
            "promotion_eligible",
        ]
    ]

    con = sqlite3.connect(path)
    try:
        for table, frame in {
            "regions": regions,
            "products": products,
            "sales": fact,
            "departments": departments,
            "employees": employees,
        }.items():
            frame.to_sql(table, con, index=False)
        con.commit()
    finally:
        con.close()
    return path
