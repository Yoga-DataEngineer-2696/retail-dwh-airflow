"""Load into MySQL: dimensions first, then the fact table. Safe to run twice.

Run:  python -m etl.load --date 2016-09-05      (validates first, then loads, then checks)
      python -m etl.load --summary              (row counts and key checksums, to compare runs)

How it stays idempotent:
  * dimensions: INSERT ... ON DUPLICATE KEY UPDATE on the business key (existing rows keep their key)
  * fact_sales: upsert on row_id, surrogate keys looked up from the dimensions
  * stg_sales_clean: that day's copy is replaced (the only DELETE here), inside one transaction
Each step is one transaction: it fully happens or not at all.
"""
import argparse
import logging
import sys
import warnings
from datetime import date
from decimal import Decimal
from pathlib import Path

import pandas as pd
from sqlalchemy import text

from etl.config import STAGING_DIR, get_engine
from etl.utils import audit_step, setup_logging
from etl.validate import ValidationError, validate

log = logging.getLogger("load")

# MySQL 8.0.20+ calls VALUES() in an upsert "deprecated" (it still works, and MariaDB and
# older MySQL need it). Hide that one harmless warning.
warnings.filterwarnings("ignore", message=".*VALUES function.*")


class LoadError(Exception):
    """The database does not contain what we just tried to load."""


DIM_TABLES = ["dim_date", "dim_product", "dim_customer", "dim_region"]

UPSERT_DIM = {
    "dim_date": """
        INSERT INTO dim_date (date_key, full_date, `day`, `month`, month_name, `quarter`, `year`, `weekday`, is_holiday, holiday_name)
        VALUES (:date_key, :full_date, :day, :month, :month_name, :quarter, :year, :weekday, :is_holiday, :holiday_name)
        ON DUPLICATE KEY UPDATE full_date = VALUES(full_date), `day` = VALUES(`day`), `month` = VALUES(`month`),
            month_name = VALUES(month_name), `quarter` = VALUES(`quarter`), `year` = VALUES(`year`),
            `weekday` = VALUES(`weekday`), is_holiday = VALUES(is_holiday), holiday_name = VALUES(holiday_name)""",
    "dim_product": """
        INSERT INTO dim_product (product_id, product_name, category, sub_category)
        VALUES (:product_id, :product_name, :category, :sub_category)
        ON DUPLICATE KEY UPDATE category = VALUES(category), sub_category = VALUES(sub_category)""",
    "dim_customer": """
        INSERT INTO dim_customer (customer_id, customer_name, segment)
        VALUES (:customer_id, :customer_name, :segment)
        ON DUPLICATE KEY UPDATE customer_name = VALUES(customer_name), segment = VALUES(segment)""",
    "dim_region": """
        INSERT INTO dim_region (country, state, city, region)
        VALUES (:country, :state, :city, :region)
        ON DUPLICATE KEY UPDATE region = VALUES(region)""",
}

INSERT_STG = """
    INSERT INTO stg_sales_clean (load_date, row_id, order_id, order_date, customer_id, customer_name, segment,
        country, state, city, region, product_id, product_name, category, sub_category,
        quantity, discount, sales, profit)
    VALUES (:load_date, :row_id, :order_id, :order_date, :customer_id, :customer_name, :segment,
        :country, :state, :city, :region, :product_id, :product_name, :category, :sub_category,
        :quantity, :discount, :sales, :profit)"""

UPSERT_FACT = """
    INSERT INTO fact_sales (row_id, date_key, product_key, customer_key, region_key, order_id,
        quantity, unit_price, discount, sales_amount, profit)
    VALUES (:row_id, :date_key, :product_key, :customer_key, :region_key, :order_id,
        :quantity, :unit_price, :discount, :sales_amount, :profit)
    ON DUPLICATE KEY UPDATE date_key = VALUES(date_key), product_key = VALUES(product_key),
        customer_key = VALUES(customer_key), region_key = VALUES(region_key), order_id = VALUES(order_id),
        quantity = VALUES(quantity), unit_price = VALUES(unit_price), discount = VALUES(discount),
        sales_amount = VALUES(sales_amount), profit = VALUES(profit)"""


def _as_date(value) -> date:
    return value if isinstance(value, date) else date.fromisoformat(str(value))


def _read(path: Path) -> pd.DataFrame:
    # Values stay as text: MySQL converts '23.3928' to an exact DECIMAL (no float rounding).
    return pd.read_csv(path, dtype=str, keep_default_na=False, na_values=[""], encoding="utf-8")


def _records(df: pd.DataFrame) -> list[dict]:
    return df.astype(object).where(df.notna(), None).to_dict("records")


def _count(conn, table: str) -> int:
    return conn.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar_one()


def _folder(run_date: date, staging_dir: Path) -> Path:
    return staging_dir / f"transformed_{run_date:%Y-%m-%d}"


def load_dimensions(run_date, staging_dir: Path = STAGING_DIR) -> dict:
    """Upsert the four dimensions. Returns how many NEW rows each one got."""
    run_date = _as_date(run_date)
    with audit_step(run_date, "load_dimensions") as step:
        frames = {name: _read(_folder(run_date, staging_dir) / f"{name}.csv") for name in DIM_TABLES}
        step.rows_in = sum(len(f) for f in frames.values())
        new_rows = {}
        with get_engine().begin() as conn:               # one transaction for all four
            for name in DIM_TABLES:
                before = _count(conn, name)
                conn.execute(text(UPSERT_DIM[name]), _records(frames[name]))
                new_rows[name] = _count(conn, name) - before
                log.info("%s: %d rows processed, %d new", name, len(frames[name]), new_rows[name])
        step.rows_out = step.rows_in
        step.message = "new rows: " + ", ".join(f"{k} {v}" for k, v in new_rows.items())
        return new_rows


def _lookup_keys(conn, fact: pd.DataFrame) -> pd.DataFrame:
    """Add product_key, customer_key, region_key to the fact rows (read from the dimensions)."""
    lookups = [
        ("SELECT product_key, product_id, product_name FROM dim_product", ["product_id", "product_name"], "product_key"),
        ("SELECT customer_key, customer_id FROM dim_customer", ["customer_id"], "customer_key"),
        ("SELECT region_key, country, state, city FROM dim_region", ["country", "state", "city"], "region_key"),
    ]
    for sql, on, key in lookups:
        dim = pd.read_sql(text(sql), conn).astype({c: "object" for c in on})
        fact = fact.astype({c: "object" for c in on}).merge(dim, on=on, how="left", validate="many_to_one")
        missing = int(fact[key].isna().sum())
        if missing:
            raise LoadError(f"{missing} fact row(s) have no {key}: the dimension row is missing (was load_dimensions run?)")
        fact[key] = fact[key].astype(int)
    return fact


def load_fact(run_date, staging_dir: Path = STAGING_DIR) -> int:
    """Copy the day into stg_sales_clean and upsert fact_sales. Returns the day's fact row count."""
    run_date = _as_date(run_date)
    with audit_step(run_date, "load_fact") as step:
        folder = _folder(run_date, staging_dir)
        fact, clean = _read(folder / "fact_sales.csv"), _read(folder / "clean_sales.csv")
        step.rows_in = len(fact)
        expected_sales = sum(Decimal(x) for x in fact["sales_amount"])
        day_key = int(f"{run_date:%Y%m%d}")

        with get_engine().begin() as conn:               # one transaction
            conn.execute(text("DELETE FROM stg_sales_clean WHERE load_date = :d"), {"d": run_date})
            conn.execute(text(INSERT_STG), _records(clean.assign(load_date=str(run_date))))
            full = _lookup_keys(conn, fact)
            cols = ["row_id", "date_key", "product_key", "customer_key", "region_key", "order_id",
                    "quantity", "unit_price", "discount", "sales_amount", "profit"]
            conn.execute(text(UPSERT_FACT), _records(full[cols]))

            # The database must now hold exactly this day's rows. More rows = stale data from an
            # earlier run: fail (and roll back) instead of silently keeping them.
            rows, total = conn.execute(
                text("SELECT COUNT(*), COALESCE(SUM(sales_amount), 0) FROM fact_sales WHERE date_key = :k"),
                {"k": day_key}).one()
            if rows != len(fact) or Decimal(total) != expected_sales:
                raise LoadError(f"after loading, MySQL has {rows} rows / sales {total} for {run_date}, "
                                f"the file has {len(fact)} rows / sales {expected_sales}")
        step.rows_out = rows
        step.message = f"stg_sales_clean {len(clean)} rows, fact_sales {rows} rows, sales {total}"
        return rows


def post_load_checks(run_date, staging_dir: Path = STAGING_DIR) -> None:
    """Check what is actually committed in MySQL for this day."""
    run_date = _as_date(run_date)
    with audit_step(run_date, "post_load_checks") as step:
        fact = _read(_folder(run_date, staging_dir) / "fact_sales.csv")
        step.rows_in = len(fact)
        day_key = int(f"{run_date:%Y%m%d}")
        problems = []
        with get_engine().connect() as conn:
            rows, total = conn.execute(
                text("SELECT COUNT(*), COALESCE(SUM(sales_amount), 0) FROM fact_sales WHERE date_key = :k"),
                {"k": day_key}).one()
            if rows != len(fact):
                problems.append(f"fact_sales has {rows} rows for the day, expected {len(fact)}")
            if Decimal(total) != sum(Decimal(x) for x in fact["sales_amount"]):
                problems.append(f"sales total in MySQL is {total}, the file says {sum(Decimal(x) for x in fact['sales_amount'])}")
            staged = conn.execute(text("SELECT COUNT(*) FROM stg_sales_clean WHERE load_date = :d"), {"d": run_date}).scalar_one()
            if staged != len(fact):
                problems.append(f"stg_sales_clean has {staged} rows for the day, expected {len(fact)}")
            orphans = conn.execute(text("""
                SELECT COALESCE(SUM(p.product_key IS NULL), 0), COALESCE(SUM(c.customer_key IS NULL), 0),
                       COALESCE(SUM(r.region_key IS NULL), 0), COALESCE(SUM(d.date_key IS NULL), 0)
                FROM fact_sales f
                LEFT JOIN dim_product p ON p.product_key = f.product_key
                LEFT JOIN dim_customer c ON c.customer_key = f.customer_key
                LEFT JOIN dim_region r ON r.region_key = f.region_key
                LEFT JOIN dim_date d ON d.date_key = f.date_key
                WHERE f.date_key = :k"""), {"k": day_key}).one()
            for name, n in zip(["product", "customer", "region", "date"], orphans):
                if n:
                    problems.append(f"{int(n)} fact row(s) point to a missing {name}")
        if problems:
            raise LoadError("; ".join(problems))
        step.rows_out = rows
        step.message = f"{rows} fact rows, sales {total}, no orphan keys"


def table_summary() -> dict:
    """Row counts and key checksums: identical before and after a re-run means idempotent."""
    out = {}
    with get_engine().connect() as conn:
        for t in DIM_TABLES + ["fact_sales", "stg_sales_clean", "audit_pipeline_runs"]:
            out[f"rows {t}"] = _count(conn, t)
        for dim, key in [("dim_product", "product_key"), ("dim_customer", "customer_key"), ("dim_region", "region_key")]:
            out[f"key checksum {dim}"] = conn.execute(text(f"SELECT COALESCE(SUM({key}), 0) FROM {dim}")).scalar_one()
        out["sum fact_sales.sales_amount"] = conn.execute(text("SELECT COALESCE(SUM(sales_amount), 0) FROM fact_sales")).scalar_one()
    return out


def load_day(run_date, staging_dir: Path = STAGING_DIR) -> None:
    validate(run_date, staging_dir)          # never load unvalidated data
    load_dimensions(run_date, staging_dir)
    load_fact(run_date, staging_dir)
    post_load_checks(run_date, staging_dir)


def print_summary() -> None:
    print("\nwarehouse summary")
    for name, value in table_summary().items():
        print(f"  {name:32s} {value}")


if __name__ == "__main__":
    setup_logging()
    parser = argparse.ArgumentParser(description="Load one day into MySQL")
    parser.add_argument("--date", help="YYYY-MM-DD")
    parser.add_argument("--summary", action="store_true", help="only print counts and checksums")
    args = parser.parse_args()
    if not args.summary:
        if not args.date:
            parser.error("give --date YYYY-MM-DD (or --summary)")
        try:
            load_day(args.date)
        except ValidationError as exc:
            print(f"\nNOT LOADED - validation failed: {exc}")
            sys.exit(1)
    print_summary()
