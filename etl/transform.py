"""Transform: clean one day's data and build the dimensions and the fact table.

Run:  python -m etl.transform --date 2016-09-05
Reads  data/staging/extracted_sales_YYYY-MM-DD.csv   (from extract_csv)
       data/staging/holidays_YYYY.json               (from extract_api, cached)
Writes data/staging/transformed_YYYY-MM-DD/*.csv

Keys: tables here use BUSINESS keys (e.g. product_id + product_name). The integer surrogate
keys are created by MySQL when the data is loaded (Phase 7), which looks them up and fills
the fact table's foreign keys.
"""
import argparse
import json
import logging
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from etl.config import STAGING_DIR
from etl.extract_api import get_holidays
from etl.utils import setup_logging

log = logging.getLogger("transform")

DATE_FORMAT = "%m/%d/%Y"
RENAME = {
    "Row ID": "row_id", "Order ID": "order_id", "Order Date": "order_date",
    "Customer ID": "customer_id", "Customer Name": "customer_name", "Segment": "segment",
    "Country": "country", "State": "state", "City": "city", "Region": "region",
    "Product ID": "product_id", "Product Name": "product_name", "Category": "category",
    "Sub-Category": "sub_category", "Quantity": "quantity", "Discount": "discount",
    "Sales": "sales", "Profit": "profit",
}
# Not carried into the warehouse (decision: no ship date/mode, no postal code).
DROPPED_COLUMNS = ["Ship Date", "Ship Mode", "Postal Code"]
TEXT_COLUMNS = ["order_id", "customer_id", "customer_name", "segment", "country", "state",
                "city", "region", "product_id", "product_name", "category", "sub_category"]


@dataclass
class TransformResult:
    run_date: date
    rows_in: int
    rows_out: int
    duplicates_dropped: int
    out_dir: Path
    dropped_row_ids: list = field(default_factory=list)
    table_rows: dict = field(default_factory=dict)


def clean_sales(raw: pd.DataFrame) -> tuple[pd.DataFrame, list[int]]:
    """Trim text, set types, derive unit_price, drop duplicate lines. Returns (clean, dropped_row_ids)."""
    df = raw.drop(columns=[c for c in DROPPED_COLUMNS if c in raw.columns]).rename(columns=RENAME)

    # Text: trim spaces; an empty value becomes a real null so validate.py can catch it.
    for col in TEXT_COLUMNS:
        df[col] = df[col].str.strip().replace("", pd.NA)

    # Types. errors="raise" (the default) stops the run on garbage like "abc" in a number column.
    df["row_id"] = pd.to_numeric(df["row_id"].str.strip().replace("", pd.NA)).astype("Int64")
    df["quantity"] = pd.to_numeric(df["quantity"].str.strip().replace("", pd.NA)).astype("Int64")
    for col in ["discount", "sales", "profit"]:
        df[col] = pd.to_numeric(df[col].str.strip().replace("", pd.NA)).round(4)
    df["order_date"] = pd.to_datetime(df["order_date"].str.strip(), format=DATE_FORMAT)

    # unit_price = Sales / (Quantity * (1 - Discount)); a zero denominator gives null, not infinity.
    denominator = (df["quantity"].astype("float64") * (1 - df["discount"])).replace(0, np.nan)
    df["unit_price"] = (df["sales"] / denominator).round(4)

    # Duplicate order lines that differ only by Row ID: keep the first, log the rest.
    same_line = [c for c in df.columns if c != "row_id"]
    is_dup = df.duplicated(subset=same_line, keep="first")
    if is_dup.any():
        log.warning("dropping %d duplicate line(s) (identical except Row ID): row_id %s",
                    is_dup.sum(), df.loc[is_dup, "row_id"].tolist())
    return df[~is_dup].reset_index(drop=True), df.loc[is_dup, "row_id"].astype(int).tolist()


def build_dim_date(year: int, holidays: list[dict], nationwide_only: bool = True) -> pd.DataFrame:
    """One row for every day of the year, with holiday info from the API."""
    days = pd.date_range(f"{year}-01-01", f"{year}-12-31", freq="D")
    names: dict[str, list[str]] = {}
    for h in holidays:
        if nationwide_only and h.get("global") is False:
            continue                       # holiday only in some states
        names.setdefault(h["date"], []).append(h["name"])
    iso = days.strftime("%Y-%m-%d")
    return pd.DataFrame({
        "date_key": days.strftime("%Y%m%d").astype(int),
        "full_date": iso,
        "day": days.day,
        "month": days.month,
        "month_name": days.month_name(),
        "quarter": days.quarter,
        "year": days.year,
        "weekday": days.day_name(),
        "is_holiday": [int(d in names) for d in iso],
        "holiday_name": ["; ".join(names[d]) if d in names else None for d in iso],
    })


def build_dimensions(clean: pd.DataFrame) -> dict[str, pd.DataFrame]:
    def distinct(cols):
        return clean[cols].drop_duplicates().sort_values(cols).reset_index(drop=True)
    return {
        "dim_product": distinct(["product_id", "product_name", "category", "sub_category"]),
        "dim_customer": distinct(["customer_id", "customer_name", "segment"]),
        "dim_region": distinct(["country", "state", "city", "region"]),
    }


def build_fact(clean: pd.DataFrame) -> pd.DataFrame:
    fact = pd.DataFrame({
        "row_id": clean["row_id"],
        "date_key": clean["order_date"].dt.strftime("%Y%m%d").astype(int),
        "order_id": clean["order_id"],
        "product_id": clean["product_id"],
        "product_name": clean["product_name"],
        "customer_id": clean["customer_id"],
        "country": clean["country"],
        "state": clean["state"],
        "city": clean["city"],
        "quantity": clean["quantity"],
        "unit_price": clean["unit_price"],
        "discount": clean["discount"],
        "sales_amount": clean["sales"],
        "profit": clean["profit"],
    })
    return fact.sort_values("row_id").reset_index(drop=True)


def transform(run_date, staging_dir: Path = STAGING_DIR, holidays: list[dict] | None = None) -> tuple[TransformResult, dict]:
    run_date = run_date if isinstance(run_date, date) else date.fromisoformat(str(run_date))
    src = staging_dir / f"extracted_sales_{run_date:%Y-%m-%d}.csv"
    log.info("transform start: %s", src)
    if not src.exists():
        raise FileNotFoundError(f"{src} not found - run extract_csv first (a SKIPPED day has nothing to transform)")

    raw = pd.read_csv(src, encoding="utf-8", dtype=str, keep_default_na=False)
    clean, dropped_ids = clean_sales(raw)

    if holidays is None:
        holidays = get_holidays(run_date.year, staging_dir=staging_dir)
    tables = {"dim_date": build_dim_date(run_date.year, holidays), **build_dimensions(clean),
              "fact_sales": build_fact(clean), "clean_sales": clean}

    out_dir = staging_dir / f"transformed_{run_date:%Y-%m-%d}"
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, table in tables.items():
        if name == "clean_sales":           # the copy that goes to stg_sales_clean
            table = table.assign(order_date=table["order_date"].dt.strftime("%Y-%m-%d"))
        table.to_csv(out_dir / f"{name}.csv", index=False, encoding="utf-8")

    result = TransformResult(run_date, len(raw), len(clean), len(dropped_ids), out_dir,
                             dropped_row_ids=dropped_ids,
                             table_rows={name: len(t) for name, t in tables.items()})
    # manifest.json: the numbers validate.py needs to reconcile row counts (files, not XCom)
    manifest = {"run_date": str(run_date), "rows_in": result.rows_in, "rows_out": result.rows_out,
                "duplicates_dropped": result.duplicates_dropped, "dropped_row_ids": dropped_ids}
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    log.info("transform done: %d rows in, %d out, %d duplicates dropped; tables: %s",
             result.rows_in, result.rows_out, result.duplicates_dropped, result.table_rows)
    return result, tables


if __name__ == "__main__":
    setup_logging()
    parser = argparse.ArgumentParser(description="Clean one day and build dimensions + fact")
    parser.add_argument("--date", required=True, help="YYYY-MM-DD")
    args = parser.parse_args()
    res, tabs = transform(args.date)
    pd.set_option("display.width", 200)
    pd.set_option("display.max_columns", 20)
    for name in ["dim_date", "dim_product", "dim_customer", "dim_region", "fact_sales"]:
        print(f"\n=== {name}: {len(tabs[name])} rows (first 5)")
        print(tabs[name].head(5).to_string(index=False))
    print(f"\nrows in {res.rows_in} -> clean {res.rows_out} (duplicates dropped: {res.duplicates_dropped})")
    print("row counts:", res.table_rows)
    print("files:", res.out_dir)
