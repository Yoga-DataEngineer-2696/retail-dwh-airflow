"""Data quality checks on one day's transformed output. Stops the run before anything is loaded.

Run:  python -m etl.validate --date 2016-09-05      (exit code 1 if any check fails)
Reads data/staging/transformed_YYYY-MM-DD/*.csv, manifest.json and extracted_sales_YYYY-MM-DD.csv.
Every check runs, so you see ALL problems at once; then one ValidationError is raised.
"""
import argparse
import json
import logging
import sys
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import pandas as pd

from etl.config import STAGING_DIR
from etl.utils import setup_logging

log = logging.getLogger("validate")

MIN_DATE = date(2000, 1, 1)

# Columns that must never be empty (every fact column is NOT NULL in MySQL).
REQUIRED = {
    "fact_sales": ["row_id", "date_key", "order_id", "product_id", "product_name", "customer_id",
                   "country", "state", "city", "quantity", "unit_price", "discount",
                   "sales_amount", "profit"],
    "dim_product": ["product_id", "product_name", "category", "sub_category"],
    "dim_customer": ["customer_id", "customer_name", "segment"],
    "dim_region": ["country", "state", "city", "region"],
    "dim_date": ["date_key", "full_date", "day", "month", "month_name", "quarter", "year",
                 "weekday", "is_holiday"],            # holiday_name may be empty
}
BUSINESS_KEYS = {
    "dim_product": ["product_id", "product_name"],
    "dim_customer": ["customer_id"],
    "dim_region": ["country", "state", "city"],
    "dim_date": ["date_key"],
    "fact_sales": ["row_id"],
}
# fact columns -> (dimension, dimension columns)
REFERENCES = {
    "product": (["product_id", "product_name"], "dim_product"),
    "customer": (["customer_id"], "dim_customer"),
    "region": (["country", "state", "city"], "dim_region"),
    "date": (["date_key"], "dim_date"),
}


class ValidationError(Exception):
    """One or more data quality checks failed."""


@dataclass
class CheckResult:
    name: str
    problems: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return not self.problems


def _read(path: Path) -> pd.DataFrame:
    # Only a truly empty cell counts as null (so a city called "NA" is not lost).
    return pd.read_csv(path, dtype=str, keep_default_na=False, na_values=[""], encoding="utf-8")


def load_tables(run_date: date, staging_dir: Path):
    folder = staging_dir / f"transformed_{run_date:%Y-%m-%d}"
    tables = {name: _read(folder / f"{name}.csv")
              for name in ["dim_date", "dim_product", "dim_customer", "dim_region", "fact_sales", "clean_sales"]}
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    extracted = _read(staging_dir / f"extracted_sales_{run_date:%Y-%m-%d}.csv")
    return tables, manifest, len(extracted)


def check_nulls(tables, **_) -> list[str]:
    problems = []
    for table, cols in REQUIRED.items():
        for col in cols:
            n = int(tables[table][col].isna().sum())
            if n:
                problems.append(f"{table}.{col}: {n} empty value(s)")
    return problems


def check_duplicates(tables, **_) -> list[str]:
    problems = []
    for table, key in BUSINESS_KEYS.items():
        n = int(tables[table].duplicated(subset=key, keep=False).sum())
        if n:
            problems.append(f"{table}: {n} row(s) share a business key {key}")
    return problems


def check_references(tables, **_) -> list[str]:
    problems = []
    fact = tables["fact_sales"]
    for name, (cols, dim_name) in REFERENCES.items():
        known = pd.MultiIndex.from_frame(tables[dim_name][cols])
        has_value = fact[cols].notna().all(axis=1)          # empty keys are reported by check 1
        missing = has_value & ~pd.MultiIndex.from_frame(fact[cols]).isin(known)
        if missing.any():
            examples = fact.loc[missing, cols].drop_duplicates().head(3).values.tolist()
            problems.append(f"fact_sales: {int(missing.sum())} row(s) with a {name} not in {dim_name}, e.g. {examples}")
    return problems


def check_values(tables, run_date, today, **_) -> list[str]:
    problems = []
    fact = tables["fact_sales"]

    def number(col):
        values = pd.to_numeric(fact[col], errors="coerce")
        bad_text = int((values.isna() & fact[col].notna()).sum())
        if bad_text:
            problems.append(f"fact_sales.{col}: {bad_text} non-numeric value(s)")
        return values

    qty, sales, disc, price = number("quantity"), number("sales_amount"), number("discount"), number("unit_price")
    number("profit")                                              # may be negative; must be a number
    if (qty <= 0).any():
        problems.append(f"quantity must be > 0: {int((qty <= 0).sum())} row(s)")
    if (sales < 0).any():
        problems.append(f"sales_amount must be >= 0: {int((sales < 0).sum())} row(s)")
    if ((disc < 0) | (disc > 1)).any():
        problems.append(f"discount must be between 0 and 1: {int(((disc < 0) | (disc > 1)).sum())} row(s)")
    if (price < 0).any():
        problems.append(f"unit_price must be >= 0: {int((price < 0).sum())} row(s)")

    if not (MIN_DATE <= run_date <= today):
        problems.append(f"run date {run_date} is outside {MIN_DATE}..{today}")
    wrong_day = fact["date_key"].notna() & (fact["date_key"] != f"{run_date:%Y%m%d}")
    if wrong_day.any():
        problems.append(f"fact_sales: {int(wrong_day.sum())} row(s) with a date_key other than {run_date:%Y%m%d}")
    days_in_year = (date(run_date.year, 12, 31) - date(run_date.year, 1, 1)).days + 1
    if len(tables["dim_date"]) != days_in_year:
        problems.append(f"dim_date has {len(tables['dim_date'])} rows, expected {days_in_year} for {run_date.year}")
    return problems


def check_reconciliation(tables, manifest, extracted_rows, **_) -> list[str]:
    problems = []
    rows_in, dropped = manifest["rows_in"], manifest["duplicates_dropped"]
    fact_rows, clean_rows = len(tables["fact_sales"]), len(tables["clean_sales"])
    if rows_in != extracted_rows:
        problems.append(f"manifest says {rows_in} rows in, but the extracted file has {extracted_rows}")
    if rows_in - dropped != fact_rows:
        problems.append(f"{rows_in} in - {dropped} duplicates dropped = {rows_in - dropped}, but fact_sales has {fact_rows}")
    if clean_rows != fact_rows:
        problems.append(f"clean_sales has {clean_rows} rows but fact_sales has {fact_rows}")
    if dropped != len(manifest["dropped_row_ids"]):
        problems.append("duplicates_dropped does not match the list of dropped row ids")
    if not problems:
        why = f"{dropped} duplicate line(s) removed (row_id {manifest['dropped_row_ids']})" if dropped else "no rows removed"
        log.info("reconciliation: %d in -> %d in fact_sales; %s", rows_in, fact_rows, why)
    return problems


CHECKS = [
    ("1 nulls in required columns", check_nulls),
    ("2 duplicate business keys", check_duplicates),
    ("3 referential integrity (business keys)", check_references),
    ("4 value checks", check_values),
    ("5 row-count reconciliation", check_reconciliation),
]


def run_checks(run_date, staging_dir: Path = STAGING_DIR, today: date | None = None) -> list[CheckResult]:
    run_date = run_date if isinstance(run_date, date) else date.fromisoformat(str(run_date))
    tables, manifest, extracted_rows = load_tables(run_date, staging_dir)
    results = []
    for name, func in CHECKS:
        result = CheckResult(name, func(tables=tables, manifest=manifest, extracted_rows=extracted_rows,
                                        run_date=run_date, today=today or date.today()))
        if result.passed:
            log.info("PASS  %s", name)
        else:
            for problem in result.problems:
                log.error("FAIL  %s -> %s", name, problem)
        results.append(result)
    return results


def validate(run_date, staging_dir: Path = STAGING_DIR, today: date | None = None) -> list[CheckResult]:
    """Run all checks; raise ValidationError (listing every problem) if any fail."""
    results = run_checks(run_date, staging_dir, today)
    failed = [r for r in results if not r.passed]
    if failed:
        lines = [f"{r.name}: {p}" for r in failed for p in r.problems]
        raise ValidationError(f"{len(lines)} problem(s) in {len(failed)} check(s) - nothing was loaded:\n  " + "\n  ".join(lines))
    log.info("all %d checks passed for %s", len(results), run_date)
    return results


if __name__ == "__main__":
    setup_logging()
    parser = argparse.ArgumentParser(description="Validate one day's transformed data")
    parser.add_argument("--date", required=True, help="YYYY-MM-DD")
    parser.add_argument("--staging-dir", type=Path, default=STAGING_DIR)
    args = parser.parse_args()
    try:
        validate(args.date, args.staging_dir)
    except ValidationError as exc:
        print(f"\nVALIDATION FAILED: {exc}")
        sys.exit(1)
    print(f"\nVALIDATION PASSED for {args.date}")
