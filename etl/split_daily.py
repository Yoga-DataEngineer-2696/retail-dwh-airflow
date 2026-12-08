"""Split the raw CSV into one file per order date.

Run:  python -m etl.split_daily
Output: data/incoming/sales_YYYY-MM-DD.csv  (original columns, original text, untouched)
"""
import logging

import pandas as pd

from etl.config import PROJECT_ROOT

log = logging.getLogger("split_daily")

RAW_FILE = PROJECT_ROOT / "data" / "raw" / "superstore.csv"
INCOMING_DIR = PROJECT_ROOT / "data" / "incoming"
ENCODING = "cp1252"        # the raw file is not UTF-8
DATE_FORMAT = "%m/%d/%Y"   # e.g. 11/8/2016


def split_daily(raw_file=RAW_FILE, out_dir=INCOMING_DIR) -> tuple[int, int]:
    """Write one sales_YYYY-MM-DD.csv per order date. Returns (files_written, rows_written)."""
    # dtype=str + keep_default_na=False: read every value as plain text so nothing is changed
    # here. Cleaning and typing belong to the transform step (Phase 5).
    df = pd.read_csv(raw_file, encoding=ENCODING, dtype=str, keep_default_na=False)
    log.info("read %d rows, %d columns from %s", len(df), df.shape[1], raw_file.name)

    # Dates are only used for grouping; the Order Date text in the files stays as it was.
    order_dates = pd.to_datetime(df["Order Date"], format=DATE_FORMAT)

    out_dir.mkdir(parents=True, exist_ok=True)
    files = rows = 0
    for day, part in df.groupby(order_dates):
        path = out_dir / f"sales_{day:%Y-%m-%d}.csv"   # overwrites only its own files
        part.to_csv(path, index=False, encoding=ENCODING)
        files += 1
        rows += len(part)

    if rows != len(df):
        raise ValueError(f"row count mismatch: read {len(df)}, wrote {rows}")
    if files != order_dates.nunique():
        raise ValueError(f"file count mismatch: {order_dates.nunique()} days, wrote {files}")
    log.info("wrote %d files (%d rows) to %s", files, rows, out_dir)
    return files, rows


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    split_daily()
