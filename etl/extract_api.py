"""Extract step 2: public holidays from the Nager.Date API (no key needed).

Run:  python -m etl.extract_api --probe          # check 2014-2017 coverage
      python -m etl.extract_api --year 2014      # fetch one year (cached in data/staging/)
Each year is fetched once and saved as data/staging/holidays_YYYY.json; later runs reuse it.
"""
import argparse
import json
import logging
import os
import time
from datetime import date
from pathlib import Path

import requests

from etl.config import STAGING_DIR
from etl.utils import setup_logging

log = logging.getLogger("extract_api")

DEFAULT_BASE_URL = "https://date.nager.at/api/v3"


class ApiError(Exception):
    """Base class for every API problem."""


class ApiClientError(ApiError):
    """4xx: our request is wrong. Retrying will not help, so we fail at once."""


class ApiUnavailableError(ApiError):
    """Timeouts, connection errors or 5xx on every attempt."""


class ApiDataError(ApiError):
    """The API answered, but the body is empty, not JSON, or not what we expect."""


def _validate(data, year: int) -> list[dict]:
    if not isinstance(data, list):
        raise ApiDataError(f"expected a JSON list for {year}, got {type(data).__name__}")
    if not data:
        raise ApiDataError(f"the API returned an empty list for {year}")
    for item in data:
        if not isinstance(item, dict) or "date" not in item or "name" not in item:
            raise ApiDataError(f"holiday entry without 'date' and 'name': {item!r}")
        try:
            d = date.fromisoformat(item["date"])
        except (TypeError, ValueError):
            raise ApiDataError(f"bad holiday date: {item['date']!r}") from None
        if d.year != year:
            raise ApiDataError(f"asked for {year} but got a holiday on {d}")
    return data


def fetch_holidays(year: int, base_url: str | None = None, country: str | None = None,
                   timeout: float | None = None, max_retries: int = 3,
                   backoff_seconds: float = 1.0, sleep=time.sleep) -> list[dict]:
    """Call the API. Retries timeouts, connection errors, 429 and 5xx (waits 1s, 2s, 4s)."""
    base_url = (base_url or os.getenv("HOLIDAY_API_BASE_URL", DEFAULT_BASE_URL)).rstrip("/")
    country = country or os.getenv("HOLIDAY_COUNTRY", "US")
    timeout = timeout or float(os.getenv("API_TIMEOUT_SECONDS", "10"))
    url = f"{base_url}/PublicHolidays/{year}/{country}"

    last_problem = "no attempt made"
    for attempt in range(1, max_retries + 2):
        try:
            resp = requests.get(url, timeout=timeout)
        except (requests.Timeout, requests.ConnectionError) as exc:
            last_problem = f"{type(exc).__name__}"
            log.warning("API attempt %d failed (%s): %s", attempt, last_problem, url)
        else:
            log.info("API attempt %d: HTTP %d from %s", attempt, resp.status_code, url)
            if resp.status_code == 200:
                try:
                    data = resp.json()
                except ValueError:
                    raise ApiDataError(f"HTTP 200 but the body is not valid JSON (url: {url})") from None
                holidays = _validate(data, year)
                log.info("API ok: %d holidays for %d", len(holidays), year)
                return holidays
            if resp.status_code == 429 or resp.status_code >= 500:
                pass  # temporary problem on their side: fall through and retry
            elif resp.status_code >= 400:
                raise ApiClientError(f"HTTP {resp.status_code} from {url} - check the URL/country/year")
            else:
                raise ApiDataError(f"unexpected HTTP {resp.status_code} from {url}")
            last_problem = f"HTTP {resp.status_code}"
        if attempt <= max_retries:
            wait = backoff_seconds * 2 ** (attempt - 1)
            log.warning("retrying in %.0fs (%d of %d retries)", wait, attempt, max_retries)
            sleep(wait)
    raise ApiUnavailableError(f"gave up after {max_retries + 1} attempts ({last_problem}): {url}")


def get_holidays(year: int, refresh: bool = False, staging_dir: Path = STAGING_DIR, **kwargs) -> list[dict]:
    """Holidays for one year: reuse the cached file, otherwise call the API and cache it."""
    cache = staging_dir / f"holidays_{year}.json"
    if cache.exists() and not refresh:
        try:
            holidays = _validate(json.loads(cache.read_text(encoding="utf-8")), year)
            log.info("cache hit: %d holidays for %d from %s", len(holidays), year, cache.name)
            return holidays
        except (ValueError, ApiDataError) as exc:
            log.warning("cache file %s is unusable (%s) - fetching again", cache.name, exc)

    holidays = fetch_holidays(year, **kwargs)
    staging_dir.mkdir(parents=True, exist_ok=True)
    tmp = cache.with_suffix(".json.tmp")           # write, then rename: never a half-written cache
    tmp.write_text(json.dumps(holidays, indent=2), encoding="utf-8")
    tmp.replace(cache)
    log.info("saved %s", cache)
    return holidays


def probe(years=range(2014, 2018)) -> bool:
    """Phase 0 question: does the API have data for every year of our sales data?"""
    all_ok = True
    for year in years:
        try:
            h = fetch_holidays(year)
            nationwide = sum(1 for x in h if x.get("global") is True)
            print(f"{year}: OK  {len(h)} holidays ({nationwide} nationwide), first: {h[0]['date']} {h[0]['name']}")
        except ApiError as exc:
            all_ok = False
            print(f"{year}: FAILED  {exc}")
    return all_ok


if __name__ == "__main__":
    setup_logging()
    parser = argparse.ArgumentParser(description="Fetch public holidays")
    parser.add_argument("--year", type=int)
    parser.add_argument("--refresh", action="store_true", help="ignore the cached file")
    parser.add_argument("--probe", action="store_true", help="check 2014-2017 without saving")
    args = parser.parse_args()
    if args.probe:
        raise SystemExit(0 if probe() else 1)
    if not args.year:
        parser.error("give --year YYYY or --probe")
    result = get_holidays(args.year, refresh=args.refresh)
    print(f"{args.year}: {len(result)} holidays")
