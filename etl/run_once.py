"""Run the whole pipeline for one day, by hand.

Run:  python -m etl.run_once --date 2016-09-05
Exit code: 0 = loaded, or no sales that day (SKIPPED); 1 = a step failed.
Prints the audit rows written during the run.
"""
import argparse
import logging
import sys
from datetime import date

from sqlalchemy import text

from etl.config import get_engine
from etl.pipeline import run_day
from etl.utils import setup_logging

log = logging.getLogger("run_once")


def _last_audit_id() -> int:
    with get_engine().connect() as conn:
        return conn.execute(text("SELECT COALESCE(MAX(run_id), 0) FROM audit_pipeline_runs")).scalar_one()


def _print_audit_since(last_id: int, run_date: date) -> None:
    sql = text("SELECT step, status, rows_in, rows_out, message FROM audit_pipeline_runs "
               "WHERE run_id > :last AND run_date = :d ORDER BY run_id")
    with get_engine().connect() as conn:
        rows = conn.execute(sql, {"last": last_id, "d": run_date}).all()
    print(f"\naudit rows for {run_date}:")
    print(f"  {'step':18s} {'status':8s} {'in':>6s} {'out':>6s}  message")
    for step, status, rows_in, rows_out, message in rows:
        print(f"  {step:18s} {status:8s} {rows_in if rows_in is not None else '-':>6} "
              f"{rows_out if rows_out is not None else '-':>6}  {(message or '')[:90]}")


def main() -> int:
    setup_logging()
    parser = argparse.ArgumentParser(description="Run the whole pipeline for one day")
    parser.add_argument("--date", required=True, help="YYYY-MM-DD")
    args = parser.parse_args()
    run_date = date.fromisoformat(args.date)

    last_id = _last_audit_id()
    try:
        status = run_day(run_date)
        exit_code = 0
    except Exception as exc:                     # the step already logged it and wrote a FAILED audit row
        log.error("run failed: %s: %s", type(exc).__name__, exc)
        status, exit_code = "FAILED", 1
    _print_audit_since(last_id, run_date)
    print(f"\nRESULT for {run_date}: {status}")
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
