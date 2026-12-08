"""Check the MySQL connection and list tables:  python -m etl.db_check"""
import logging

from sqlalchemy import text

from etl.config import get_engine

log = logging.getLogger("db_check")


def main() -> None:
    engine = get_engine()
    with engine.connect() as conn:
        version, db = conn.execute(text("SELECT VERSION(), DATABASE()")).one()
        log.info("connected: MySQL %s, database=%s", version, db)
        tables = [r[0] for r in conn.execute(text("SHOW TABLES"))]
        log.info("%d tables: %s", len(tables), ", ".join(tables) or "(none yet)")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    main()
