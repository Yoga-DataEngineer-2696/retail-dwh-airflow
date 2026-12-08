"""Extract step 1: read one day's sales file.

Run:  python -m etl.extract_csv --date 2014-01-03
Reads data/incoming/sales_YYYY-MM-DD.csv, checks it, copies it to data/staging/.
"""
import argparse
import logging
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import pandas as pd

from etl.config import INCOMING_DIR, STAGING_DIR
from etl.utils import setup_logging

log = logging.getLogger("extract_csv")

ENCODING_IN = "cp1252"      # the raw/daily files are not UTF-8
DATE_FORMAT = "%m/%d/%Y"
EXPECTED_COLUMNS = [
    "Row ID", "Order ID", "Order Date", "Ship Date", "Ship Mode", "Customer ID",
    "Customer Name", "Segment", "Country", "City", "State", "Postal Code", "Region",
    "Product ID", "Category", "Sub-Category", "Product Name", "Sales", "Quantity",
    "Discount", "Profit",
]


@dataclass
class ExtractResult:
    run_date: date
    status: str          # SUCCESS or SKIPPED (the audit table uses the same words)
    rows: int
    path: Path | None    # staging file, None when skipped
    message: str


def _as_date(value) -> date:
    return value if isinstance(value, date) else date.fromisoformat(str(value))


def extract_csv(run_date, incoming_dir: Path = INCOMING_DIR, staging_dir: Path = STAGING_DIR) -> ExtractResult:
    run_date = _as_date(run_date)
    src = incoming_dir / f"sales_{run_date:%Y-%m-%d}.csv"
    log.info("extract_csv start: %s", src)

    if not src.exists():
        msg = f"no file for {run_date} (no sales that day) - skipping"
        log.warning(msg)
        return ExtractResult(run_date, "SKIPPED", 0, None, msg)

    # Everything is read as plain text; typing and cleaning happen in transform.
    df = pd.read_csv(src, encoding=ENCODING_IN, dtype=str, keep_default_na=False)

    missing = [c for c in EXPECTED_COLUMNS if c not in df.columns]
    if missing:
        raise ValueError(f"{src.name}: missing columns {missing}")
    if df.empty:
        msg = f"{src.name} has a header but no rows - skipping"
        log.warning(msg)
        return ExtractResult(run_date, "SKIPPED", 0, None, msg)

    # Every row in the file must belong to this day, or the split/load is wrong.
    wrong = (pd.to_datetime(df["Order Date"], format=DATE_FORMAT) != pd.Timestamp(run_date)).sum()
    if wrong:
        raise ValueError(f"{src.name}: {wrong} rows have an Order Date other than {run_date}")

    staging_dir.mkdir(parents=True, exist_ok=True)
    out = staging_dir / f"extracted_sales_{run_date:%Y-%m-%d}.csv"
    df.to_csv(out, index=False, encoding="utf-8")   # from here on, files are UTF-8
    log.info("extract_csv done: %d rows read, wrote %s", len(df), out)
    return ExtractResult(run_date, "SUCCESS", len(df), out, "ok")


if __name__ == "__main__":
    setup_logging()
    parser = argparse.ArgumentParser(description="Extract one day's sales file")
    parser.add_argument("--date", required=True, help="YYYY-MM-DD")
    args = parser.parse_args()
    print(extract_csv(args.date))
