"""Settings and the database connection. Reads .env (never commit it)."""
import os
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


def get_engine():
    """SQLAlchemy engine for the MySQL warehouse (database retail_dwh)."""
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
