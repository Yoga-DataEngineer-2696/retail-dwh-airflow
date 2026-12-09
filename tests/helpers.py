"""Small fake data for the tests: one sales day (2016-09-05) with 4 lines, the last a duplicate."""
from datetime import date
from pathlib import Path

import pandas as pd

from etl.extract_csv import EXPECTED_COLUMNS

RUN_DATE = date(2016, 9, 5)
TODAY = date(2026, 12, 8)          # fixed, so the date-range check is repeatable
HOLIDAYS_2016 = [
    {"date": "2016-09-05", "name": "Labour Day", "global": True},
    {"date": "2016-10-31", "name": "Halloween", "global": False},     # only some states: not flagged
]


def row(row_id, **changes) -> dict:
    base = {
        "Row ID": str(row_id), "Order ID": "CA-2016-1", "Order Date": "9/5/2016", "Ship Date": "9/9/2016",
        "Ship Mode": "Standard Class", "Customer ID": "AA-100", "Customer Name": "Ann Adams",
        "Segment": "Consumer", "Country": "United States", "City": "Austin", "State": "Texas",
        "Postal Code": "73301", "Region": "Central", "Product ID": "FUR-1", "Category": "Furniture",
        "Sub-Category": "Chairs", "Product Name": "Chair A", "Sales": "100", "Quantity": "2",
        "Discount": "0.2", "Profit": "10",
    }
    base.update(changes)
    return base


THIRD_LINE = {"Order ID": "CA-2016-2", "Customer ID": "BB-200", "Customer Name": "Bob Brown",
              "Segment": "Corporate", "City": "Boston", "State": "Massachusetts", "Region": "East",
              "Sales": "50", "Quantity": "1", "Discount": "0", "Profit": "-5"}


def sample_rows() -> list[dict]:
    return [
        row(1),
        row(2, **{"Product ID": "OFF-1", "Category": "Office Supplies", "Sub-Category": "Paper",
                  "Product Name": "Paper B", "Sales": "20", "Quantity": "4", "Discount": "0", "Profit": "5"}),
        row(3, **THIRD_LINE),
        row(4, **THIRD_LINE),            # identical to row 3 except Row ID -> must be dropped
    ]


def write_extracted(staging_dir: Path, rows: list[dict], run_date: date = RUN_DATE) -> Path:
    path = staging_dir / f"extracted_sales_{run_date:%Y-%m-%d}.csv"
    pd.DataFrame(rows, columns=EXPECTED_COLUMNS).to_csv(path, index=False, encoding="utf-8")
    return path


def edit_csv(path: Path, change) -> None:
    """Load a CSV as text, let `change` modify it (in place or by returning a new frame), save it."""
    df = pd.read_csv(path, dtype=str, keep_default_na=False, na_values=[""])
    result = change(df)
    (df if result is None else result).to_csv(path, index=False)
