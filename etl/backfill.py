"""Load many days, one after another, with the same run_day() the Airflow DAG uses.

Run:  python -m etl.backfill --dry-run                         (just list the days)
      python -m etl.backfill --start 2014-01-01 --end 2014-01-31
      python -m etl.backfill                                   (every daily file)
Only days that have a file in data/incoming/ are processed. It stops at the first failed day
and tells you which one, so you can fix the problem and continue with --start <that day>.
Safe to re-run: loading a day twice changes nothing. Full log: logs/etl.log.
"""
import argparse
import logging
import sys
import time
from datetime import date

from etl.config import INCOMING_DIR
from etl.load import print_summary
from etl.pipeline import run_day
from etl.utils import setup_logging

log = logging.getLogger("backfill")


def incoming_days(start: date | None = None, end: date | None = None) -> list[date]:
    days = sorted(date.fromisoformat(p.stem.removeprefix("sales_")) for p in INCOMING_DIR.glob("sales_*.csv"))
    return [d for d in days if (start is None or d >= start) and (end is None or d <= end)]


def backfill(days: list[date], progress_every: int = 50) -> int:
    """Returns 0 if every day worked, 1 if it stopped at a failed day."""
    started = time.time()
    counts = {"SUCCESS": 0, "SKIPPED": 0}
    for i, day in enumerate(days, 1):
        try:
            counts[run_day(day)] += 1
        except Exception as exc:       # the step already wrote a FAILED audit row
            print(f"\nSTOPPED at {day} (day {i} of {len(days)}): {type(exc).__name__}: {str(exc)[:300]}")
            print(f"Fix the problem, then continue with:  python -m etl.backfill --start {day}")
            return 1
        if i % progress_every == 0 or i == len(days):
            minutes = (time.time() - started) / 60
            print(f"[{i:>5}/{len(days)}] up to {day}   loaded {counts['SUCCESS']}, skipped {counts['SKIPPED']}   {minutes:.1f} min")
    return 0


if __name__ == "__main__":
    setup_logging()
    logging.getLogger().handlers[0].setLevel(logging.WARNING)   # console: warnings only; logs/etl.log keeps everything
    parser = argparse.ArgumentParser(description="Load many days in order")
    parser.add_argument("--start", type=date.fromisoformat, help="first day, YYYY-MM-DD")
    parser.add_argument("--end", type=date.fromisoformat, help="last day, YYYY-MM-DD")
    parser.add_argument("--dry-run", action="store_true", help="only list how many days would be loaded")
    args = parser.parse_args()

    selected = incoming_days(args.start, args.end)
    if not selected:
        sys.exit("no daily files in that range (did you run etl.split_daily?)")
    print(f"{len(selected)} day(s): {selected[0]} to {selected[-1]}")
    if args.dry_run:
        sys.exit(0)
    code = backfill(selected)
    if code == 0:
        print_summary()
    sys.exit(code)
