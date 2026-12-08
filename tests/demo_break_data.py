"""Demo: break a COPY of one day's data on purpose and show validate.py catches it.

Run:  python tests/demo_break_data.py --date 2016-09-05
Needs: extract_csv and transform already run for that date. The real files are never changed.
(Phase 8 turns these cases into pytest tests.)
"""
import argparse
import logging
import shutil
import sys
import tempfile
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from etl.config import STAGING_DIR                      # noqa: E402
from etl.validate import ValidationError, validate      # noqa: E402


def edit(csv_path: Path, change):
    df = pd.read_csv(csv_path, dtype=str, keep_default_na=False, na_values=[""])
    result = change(df)                  # a change edits in place, or returns a new frame
    df = df if result is None else result
    df.to_csv(csv_path, index=False)


def blank_customer(df):
    df.loc[0, "customer_id"] = None


def orphan_product(df):
    df.loc[1, "product_id"] = "FUR-XX-99999999"


def duplicate_row_id(df):
    df.loc[1, "row_id"] = df.loc[0, "row_id"]


def zero_quantity(df):
    df.loc[0, "quantity"] = "0"


def lose_a_row(df):
    return df.drop(index=0)


CASES = [
    ("null key + orphan product (both at once)", [blank_customer, orphan_product]),
    ("duplicate row_id", [duplicate_row_id]),
    ("quantity = 0", [zero_quantity]),
    ("a fact row goes missing (reconciliation)", [lose_a_row]),
]

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", required=True)
    args = parser.parse_args()
    logging.disable(logging.CRITICAL)                   # show only our summary, not the log lines

    for title, changes in CASES:
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp)
            shutil.copy(STAGING_DIR / f"extracted_sales_{args.date}.csv", copy)
            shutil.copytree(STAGING_DIR / f"transformed_{args.date}", copy / f"transformed_{args.date}")
            for change in changes:
                edit(copy / f"transformed_{args.date}" / "fact_sales.csv", change)
            print(f"\n### {title}")
            try:
                validate(args.date, copy)
                print("   NOT CAUGHT (this would be a bug)")
            except ValidationError as exc:
                print("   caught ->\n  " + str(exc).split("\n", 1)[1])
