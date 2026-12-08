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
