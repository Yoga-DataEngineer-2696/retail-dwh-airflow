"""Run a .sql file against the warehouse:  python -m etl.run_sql sql/02_create_tables.sql"""
import logging
import sys
from pathlib import Path

from etl.config import get_engine

log = logging.getLogger("run_sql")


def split_statements(text: str) -> list[str]:
    """Drop '--' comment lines, then split on ';' (our scripts have no ';' inside strings)."""
    lines = [ln for ln in text.splitlines() if not ln.strip().startswith("--")]
    return [s.strip() for s in "\n".join(lines).split(";") if s.strip()]


def run_sql_file(path: str) -> int:
    statements = split_statements(Path(path).read_text(encoding="utf-8"))
    engine = get_engine()
    with engine.connect() as conn:
        for i, stmt in enumerate(statements, 1):
            conn.exec_driver_sql(stmt)
            log.info("statement %d/%d ok: %s", i, len(statements), stmt.splitlines()[0][:70])
    return len(statements)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if len(sys.argv) != 2:
        sys.exit("usage: python -m etl.run_sql <file.sql>")
    n = run_sql_file(sys.argv[1])
    log.info("done: %d statements from %s", n, sys.argv[1])
