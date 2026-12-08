# Project: Retail Sales Data Warehouse with Airflow-Orchestrated ETL (Star Schema + Power BI)

## Goal
An automated, end-to-end pipeline that:
1. Ingests daily retail sales files (CSV) and enrichment data from a public REST API,
2. Cleans and validates them with Python/Pandas (nulls, duplicates, referential integrity),
3. Loads them into a MySQL data warehouse modeled as a star schema (fact + dimensions),
4. Is orchestrated daily by Apache Airflow (DAG, task dependencies, retries, scheduling, logging, error handling),
5. Feeds a Power BI dashboard showing sales trends, top products and regional performance.

## About me (how to work with me)
- Beginner-to-intermediate data engineer moving from civil design engineering. Learning + portfolio project.
- Explain WHY in 1-2 plain sentences. No long lectures.
- Simple, readable code. Small steps. After each step tell me how to run it and what output to expect.
- For big tasks, show a short plan first and wait for my "go".

## Tech stack
- Python 3.11+ (venv `.venv`), pandas, requests, SQLAlchemy, PyMySQL (+ cryptography for MySQL 8 login), python-dotenv, pytest
- MySQL (my existing server on Windows; do NOT install another database server)
- Apache Airflow (local, Ubuntu WSL or Docker)
- Power BI Desktop (Windows) - I build the dashboard myself; you guide me
- Git + GitHub

## Environment
- Windows + Ubuntu WSL. Give bash commands by default. Airflow runs in WSL or Docker, not native Windows.
- MySQL runs on Windows. Python/Airflow in WSL reach it through the Windows host address (`MYSQL_HOST` in `.env`), port 3306.
- Power BI runs on Windows and connects to the same MySQL on localhost:3306.
- Never hard-code credentials/keys. Use `.env` (gitignored) and Airflow Connections/Variables. Keep `.env.example`.

## Data sources
Dataset notes (Phase 0): Superstore, 9,994 rows, 2014-01-03 to 2017-12-30. Read with `encoding='cp1252'`; parse dates as `%m/%d/%Y`; trim product names; negative Profit is valid; drop and log the 1 duplicate that differs only by Row ID.
1. **Retail sales CSV** (orders, products, customers, location). To simulate a daily feed, split the file by order date into `data/incoming/sales_YYYY-MM-DD.csv`; each DAG run processes one day's file.
2. **Public REST API (free, no key)**: Nager.Date public holidays `https://date.nager.at/api/v3/publicholidays/{year}/US` adds `is_holiday` / `holiday_name` to `dim_date`. Fallback: Frankfurter exchange rates. Check the API's current docs before coding.

## Warehouse design (MySQL database `retail_dwh`, no schemas)
One database. Staging and audit tables use prefixes: `stg_` and `audit_`.

Fact:
- `fact_sales`: sales_key (PK), row_id (CSV Row ID, UNIQUE), date_key, product_key, customer_key, region_key, order_id, quantity, unit_price (derived: Sales / (Quantity * (1 - Discount))), discount, sales_amount (= Sales, already net of discount), profit. Grain: one row per order line.

Dimensions:
- `dim_date`: date_key (YYYYMMDD), full_date, day, month, month_name, quarter, year, weekday, is_holiday, holiday_name
- `dim_product`: product_key (surrogate), product_id, product_name, category, sub_category. Business key = (product_id, product_name).
- `dim_customer`: customer_key, customer_id, customer_name, segment
- `dim_region`: region_key, country, state, city, region. Business key = (country, state, city). No postal code.

Other tables:
- `stg_sales_clean`: clean copy of each day's load (PK load_date + row_id)
- `audit_pipeline_runs`: run_date, step, rows_in, rows_out, status, message (for monitoring)

Rules: surrogate integer keys in dimensions, keep business keys; all fact foreign keys must exist in dimensions; PKs, FKs and indexes created by SQL scripts in `sql/`.

## Folder structure
```
retail-dwh-airflow/
  CLAUDE.md
  PROJECT_PLAN.md
  README.md
  requirements.txt
  .env.example
  .gitignore
  data/
    raw/           # original full CSV
    incoming/      # daily files that Airflow picks up
    staging/       # cleaned files between tasks
  dags/
    retail_dwh_dag.py
  etl/
    config.py          # .env settings + MySQL engine
    run_sql.py         # run a .sql file:  python -m etl.run_sql sql/02_create_tables.sql
    db_check.py        # test the connection, list tables
    extract_csv.py
    extract_api.py     # timeout, status check, retries, JSON validation
    transform.py       # clean + build dims and fact
    validate.py        # data quality checks
    load.py            # dims first, then fact; idempotent
    utils.py           # logging, audit helpers
  sql/
    01_create_database.sql
    02_create_tables.sql
    03_analysis_queries.sql
  tests/
  docs/                # architecture diagram, ER diagram, screenshots
  powerbi/             # notes, optional .pbix
```
Keep ETL logic in `etl/` as plain Python functions; the DAG only calls them (testable without Airflow).

## DAG design (`retail_dwh_daily`)
`extract_csv` and `extract_api` (parallel) >> `transform` >> `validate` >> `load_dimensions` >> `load_fact` >> `post_load_checks`
- Daily schedule; `catchup` decision explained in a comment (I want to be able to backfill past days using the daily files)
- `max_active_runs=1`, `retries=3`, retry delay with backoff
- Pass data between tasks via files in `data/staging/`, not large XCom values
- Every task safe to re-run (idempotent)

## Data quality checks (validate.py + post-load checks)
1. Nulls in key columns (ids, dates, quantity, sales_amount)
2. Duplicates: business keys in dimensions, `row_id` in fact
3. Referential integrity: every fact FK exists in its dimension
4. Value checks: quantity > 0, sales_amount >= 0, dates in sensible range
5. Row-count reconciliation: rows in vs rows loaded, with removed rows explained in the log
Failure = log clearly, raise an error, stop before writing bad data.

## Error handling + logging
- API: timeout, status code checks, handle empty/invalid JSON, retry on 5xx/timeouts, fail clearly on 4xx. If enrichment is unavailable, decide with me whether to continue without it (and log it) or fail.
- Use `logging` (not `print`): step start/end, rows read/written, API status, error messages.
- Write one row per step to `audit_pipeline_runs`.
- Do not swallow exceptions; let Airflow mark the task failed and retry.

## Idempotency
- Dimensions: upsert on business key (`INSERT ... ON DUPLICATE KEY UPDATE`).
- Fact: delete-and-insert for the processed date, or upsert on `row_id`. Tell me which you chose and why.
- Running a day twice must not change row counts.

## Commands
- Env: `python3 -m venv .venv && source .venv/bin/activate`
- Install: `pip install -r requirements.txt`
- Test DB connection: `python -m etl.db_check`
- Run a SQL file: `python -m etl.run_sql sql/02_create_tables.sql`
- Run one day by hand: `python -m etl.run_once --date YYYY-MM-DD`
- Tests: `pytest -q`
- Airflow: give me current install/run steps for WSL or Docker when we reach that phase.

## How Claude should work here
- Read `PROJECT_PLAN.md` for the current phase; stay in that phase.
- Make it work by hand first, then wrap it in Airflow.
- Run code/tests and show results before saying "done".
- Small Git commits with clear messages. Ask before pushing.
- Ask before DROP/TRUNCATE or deleting data.
- Tick checkboxes in `PROJECT_PLAN.md` as tasks finish.
- Power BI: you cannot open it. Give me step-by-step instructions, DAX measures and a dashboard layout; I build it.
