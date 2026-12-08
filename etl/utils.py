"""Small shared helpers: logging setup (console + logs/etl.log)."""
import logging

from etl.config import LOG_DIR

LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"


def setup_logging(level: int = logging.INFO) -> None:
    """Log to the console and to logs/etl.log. Call once, at the start of a script."""
    LOG_DIR.mkdir(exist_ok=True)
    logging.basicConfig(
        level=level,
        format=LOG_FORMAT,
        handlers=[logging.StreamHandler(), logging.FileHandler(LOG_DIR / "etl.log", encoding="utf-8")],
    )


# ---------------------------------------------------------------- audit helpers
from contextlib import contextmanager  # noqa: E402
from datetime import date  # noqa: E402

from sqlalchemy import text  # noqa: E402

_log = logging.getLogger("audit")


class StepInfo:
    """Filled in by the step; written to audit_pipeline_runs when the step ends."""
    def __init__(self):
        self.rows_in = None
        self.rows_out = None
        self.status = "SUCCESS"      # a step may set "SKIPPED"
        self.message = ""


def write_audit(run_date: date, step: str, rows_in, rows_out, status: str, message: str = "", engine=None) -> None:
    """Insert one row into audit_pipeline_runs."""
    from etl.config import get_engine   # imported here so utils works without a database
    engine = engine or get_engine()
    with engine.begin() as conn:
        conn.execute(
            text("INSERT INTO audit_pipeline_runs (run_date, step, rows_in, rows_out, status, message) "
                 "VALUES (:run_date, :step, :rows_in, :rows_out, :status, :message)"),
            {"run_date": run_date, "step": step, "rows_in": rows_in, "rows_out": rows_out,
             "status": status, "message": (message or "")[:2000]},
        )


@contextmanager
def audit_step(run_date: date, step: str, engine=None):
    """Wrap a step: logs start/end and writes one audit row (SUCCESS, SKIPPED or FAILED).
    The original error is always re-raised, so Airflow still sees the task fail."""
    info = StepInfo()
    _log.info("%s start (run_date=%s)", step, run_date)
    try:
        yield info
    except Exception as exc:
        _log.error("%s FAILED: %s: %s", step, type(exc).__name__, exc)
        try:
            write_audit(run_date, step, info.rows_in, info.rows_out, "FAILED", f"{type(exc).__name__}: {exc}", engine)
        except Exception:
            _log.exception("could not write the FAILED audit row for %s", step)   # never hide the real error
        raise
    else:
        write_audit(run_date, step, info.rows_in, info.rows_out, info.status, info.message, engine)
        _log.info("%s %s: rows_in=%s rows_out=%s %s", step, info.status, info.rows_in, info.rows_out, info.message)
