"""The pipeline steps, each writing its own audit row. Used by run_once.py now and by the
Airflow DAG in Phase 9 (the DAG just calls these functions).

Load steps (load_dimensions, load_fact, post_load_checks) already write their own audit rows.
"""
import logging
from datetime import date
from pathlib import Path

from etl.config import STAGING_DIR
from etl.extract_api import get_holidays
from etl.extract_csv import ExtractResult
from etl.extract_csv import extract_csv as _extract_csv
from etl.load import load_dimensions, load_fact, post_load_checks
from etl.transform import transform as _transform
from etl.utils import audit_step
from etl.validate import validate as _validate

log = logging.getLogger("pipeline")


def _as_date(value) -> date:
    return value if isinstance(value, date) else date.fromisoformat(str(value))


def step_extract_csv(run_date, staging_dir: Path = STAGING_DIR) -> ExtractResult:
    run_date = _as_date(run_date)
    with audit_step(run_date, "extract_csv") as step:
        result = _extract_csv(run_date, staging_dir=staging_dir)
        step.rows_in = step.rows_out = result.rows
        step.status, step.message = result.status, result.message     # SUCCESS or SKIPPED
    return result


def step_extract_api(run_date, staging_dir: Path = STAGING_DIR) -> int:
    run_date = _as_date(run_date)
    with audit_step(run_date, "extract_api") as step:
        holidays = get_holidays(run_date.year, staging_dir=staging_dir)
        step.rows_out = len(holidays)
        step.message = f"{len(holidays)} holidays for {run_date.year}"
    return len(holidays)


def step_transform(run_date, staging_dir: Path = STAGING_DIR):
    run_date = _as_date(run_date)
    with audit_step(run_date, "transform") as step:
        result, _tables = _transform(run_date, staging_dir)
        step.rows_in, step.rows_out = result.rows_in, result.rows_out
        step.message = f"{result.duplicates_dropped} duplicate line(s) dropped"
    return result


def step_validate(run_date, staging_dir: Path = STAGING_DIR) -> None:
    run_date = _as_date(run_date)
    with audit_step(run_date, "validate") as step:
        results = _validate(run_date, staging_dir)
        step.message = f"{len(results)} checks passed"


def run_day(run_date, staging_dir: Path = STAGING_DIR) -> str:
    """Run the whole flow for one day. Returns 'SUCCESS' or 'SKIPPED'; raises if a step fails."""
    run_date = _as_date(run_date)
    if step_extract_csv(run_date, staging_dir).status == "SKIPPED":
        log.warning("%s: no sales file, nothing else to do", run_date)
        return "SKIPPED"
    step_extract_api(run_date, staging_dir)
    step_transform(run_date, staging_dir)
    step_validate(run_date, staging_dir)
    load_dimensions(run_date, staging_dir)
    load_fact(run_date, staging_dir)
    post_load_checks(run_date, staging_dir)
    return "SUCCESS"
