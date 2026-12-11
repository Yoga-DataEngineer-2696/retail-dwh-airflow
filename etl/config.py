"""Settings and the database connection. Reads .env (never commit it)."""
import os
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.engine import URL

PROJECT_ROOT = Path(__file__).resolve().parents[1]
INCOMING_DIR = PROJECT_ROOT / "data" / "incoming"
STAGING_DIR = PROJECT_ROOT / "data" / "staging"
LOG_DIR = PROJECT_ROOT / "logs"
load_dotenv(PROJECT_ROOT / ".env")


def _need(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Missing {name} in .env (see .env.example)")
    return value


@lru_cache(maxsize=1)
def get_engine():
    """SQLAlchemy engine for the MySQL warehouse (database retail_dwh).

    Built once per process and reused. Every engine keeps its own pool of open connections, so
    creating a new one for each query leaks connections until MySQL says "Too many connections".
    """
    url = URL.create(
        "mysql+pymysql",
        username=_need("MYSQL_USER"),
        password=_need("MYSQL_PASSWORD"),
        host=_need("MYSQL_HOST"),
        port=int(os.getenv("MYSQL_PORT", "3306")),
        database=_need("MYSQL_DB"),
        query={"charset": "utf8mb4"},
    )
    return create_engine(url, pool_pre_ping=True, connect_args={"connect_timeout": 10})
