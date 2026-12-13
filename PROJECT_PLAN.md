# Project Plan - Retail Sales Data Warehouse with Airflow-Orchestrated ETL

Current phase: **Done - all phases complete**

Copy the prompt under each phase into Claude Code. Finish, test, commit, then move on.

**Database: MySQL** running on Windows (existing server), reached from Ubuntu WSL. One database `retail_dwh`, no schemas; staging and audit tables use the `stg_` and `audit_` prefixes. Do not install any other database server.

---

## Phase 0 - Data + design (DONE)
- [x] Choose a retail sales CSV with orders, products, customers and location columns
- [x] Choose a free public API for enrichment (public holidays for dim_date is a good fit)
- [x] Agree on star schema, staging and audit tables

Decisions:
- Dataset: Superstore (`superstore.csv_` -> `data/raw/superstore.csv`), read with `encoding="cp1252"`, dates `%m/%d/%Y`.
- API: Nager.Date public holidays (test 2014-2017 coverage in Phase 4; fallback Frankfurter).
- `dim_product`: one row per distinct (product_id, product_name) pair; that pair is the business key (1,894 rows; this removes the "same ID, different name" conflict).
- `dim_region`: country, state, city, region. No postal code (604 rows; each city belongs to one region).
- `fact_sales`: one row per order line; unique key is `row_id` (the CSV Row ID).
- Drop and log the 1 duplicate that differs only by Row ID. No ship date or ship mode for now.
- Tables: `dim_date`, `dim_product`, `dim_customer`, `dim_region`, `fact_sales`, `stg_*` (staging), `audit_pipeline_runs`, all in database `retail_dwh`.

Prompt:
> Read CLAUDE.md and PROJECT_PLAN.md. Inspect the CSV in data/raw/ and list columns and data problems. Suggest 2-3 free public APIs (no payment) that can enrich this data, checking current docs. Then propose the final star schema mapping. No code yet.

## Phase 1 - Repo setup (DONE)
- [x] Folder structure, .gitignore, .env.example, requirements.txt, git init

Prompt:
> Do Phase 1. Create the folder structure from CLAUDE.md, .gitignore (.env, .venv, data, logs), .env.example, requirements.txt, and make the first commit.

## Phase 2 - MySQL + tables (DONE)
- [x] Update leftovers: `.env.example` (MYSQL_* settings), `requirements.txt` (MySQL driver instead of the Postgres one), CLAUDE.md
- [x] Confirm the Windows MySQL server is reachable from WSL (host, port, user); no new server installed
- [x] Create database `retail_dwh` and a project user (password only in `.env`)
- [x] Create tables (dim_*, fact_sales, stg_*, audit_pipeline_runs) with PKs, FKs, indexes

Prompt:
> Do Phase 2. My MySQL server runs on Windows; do not install a database server. Show how to reach it from WSL, write sql/01_create_database.sql and sql/02_create_tables.sql for the design in CLAUDE.md (database retail_dwh, stg_ and audit_ prefixes), and show how to verify the tables.

## Phase 3 - Simulate daily files (DONE)
- [x] Script that splits the raw CSV into daily files in `data/incoming/`

Prompt:
> Do Phase 3. Write a small script that splits the raw CSV by order date into data/incoming/sales_YYYY-MM-DD.csv. Run it and show how many files were created.

## Phase 4 - Extract (CSV + API) (DONE)
Notes: Nager.Date returns 16 US holidays per year for 2014-2017 (10 nationwide). A day with no file = SKIPPED. API down after retries = fail, unless the year is cached in data/staging/holidays_YYYY.json.
- [x] extract_csv.py reads one day's file
- [x] extract_api.py with timeout, status checks, retries, invalid-JSON handling, logging

Prompt:
> Do Phase 4. Write extract_csv.py and extract_api.py. Run both and show row counts and logs. Then simulate an API failure (wrong URL) and show how it is handled.

## Phase 5 - Transform (DONE)
Notes: output per day in `data/staging/transformed_YYYY-MM-DD/` (dim_date for the whole year, dim_product, dim_customer, dim_region, fact_sales, clean_sales). Only the 10 nationwide holidays count as `is_holiday`. The duplicate pair (rows 3406/3407) keeps 3406.
- [x] Clean types, text, nulls, duplicates
- [x] Build dim_date (with holiday info), dim_product, dim_customer, dim_region and fact_sales (business keys; MySQL assigns the surrogate keys at load)

Prompt:
> Do Phase 5. Write transform.py to clean the data and build the 4 dimensions and fact_sales. Show first 5 rows and row counts of each.

## Phase 6 - Validation (DONE)
Notes: all 5 checks run and report together; any failure raises ValidationError before loading. transform writes manifest.json for the row reconciliation. Demo of broken data: `python tests/demo_break_data.py --date YYYY-MM-DD`.
- [x] validate.py: nulls, duplicates, referential integrity, value checks, row reconciliation

Prompt:
> Do Phase 6. Write validate.py with the checks in CLAUDE.md. Test it by deliberately breaking a copy of the data (null key, orphan product) and show it catches both.

## Phase 7 - Load (idempotent) + audit (DONE)
Notes: each load step is one transaction. Fact upsert on row_id; stg_sales_clean replaced per day (the only DELETE). A stale row in the database for a loaded day makes load_fact fail and roll back. Loading all 1,237 days gave 9,993 fact rows, sales 2,296,919.4883 (matches the CSV minus the dropped duplicate). Surrogate keys may have gaps after upserts on MySQL 8 (harmless).
- [x] load.py: dimensions first (MySQL upserts with `INSERT ... ON DUPLICATE KEY UPDATE`), then fact (surrogate keys read back from the dimensions; upsert on row_id); copy of the day into stg_sales_clean
- [x] Write results to `audit_pipeline_runs`
- [x] Re-running the same day keeps row counts unchanged

Prompt:
> Do Phase 7. Write load.py using SQLAlchemy and my .env settings (MySQL), with idempotent loads and audit logging. Run the same day twice and prove the row counts do not change.

## Phase 8 - Run by hand + tests (DONE)
Notes: 59 pytest tests (no database or internet needed). Run them with plain `pytest` (pytest.ini already adds -q). `python -m etl.run_once --date YYYY-MM-DD` prints the audit rows; exit code 1 on failure.
- [x] `etl/run_once.py --date YYYY-MM-DD` runs the whole flow (steps with audit rows live in `etl/pipeline.py`; the DAG will reuse them)
- [x] pytest tests for transform, validation, and API error handling (mocked responses)

Prompt:
> Do Phase 8. Add run_once.py and pytest tests, including mocked API failures. Run the tests and show the result.

## Phase 9 - Airflow DAG (DONE)
Setup used: Airflow 3.4.0 in its own venv `.venv-airflow` (installed with the official constraints file), `airflow standalone` (SQLite), `source scripts/airflow_env.sh` before every Airflow command. DAG is paused when created; catchup=False; backfill with `--max-active-runs 1` (verified: 5 backfill days ran one after another, ~13 s each). Un-pausing creates one scheduled run for the latest day (no file -> skipped tasks, still success). Screenshot of the DAG runs list: docs/airflow_dag_runs.png.
- [x] Install Airflow locally (WSL or Docker)
- [x] DAG `retail_dwh_daily` with parallel extracts, dependencies, retries, schedule
- [x] Trigger a run and see it succeed in the UI
- [x] Backfill several past days

Prompt:
> Do Phase 9. Give me current, working steps to install and run Airflow locally in WSL (or Docker), then write the DAG from CLAUDE.md that calls my etl/ functions. Tell me how to trigger it, backfill past days, and check logs in the UI.

## Phase 10 - Failure + recovery demo (DONE)
Notes: guide in docs/failure_recovery_demo.md. Verified with your audit rows for 2017-12-30: 3 FAILED extract_api attempts, then SUCCESS and all later steps; nothing loaded in between. Retry waits are 1-2, 2-4, 4-8 minutes (random jitter). A cached holiday year hides an outage by design.
- [x] Break the API on purpose; confirm retries and clean failure
- [x] Fix it; next run recovers without manual cleanup
- [x] Screenshots of the DAG graph, a retried task and logs saved in `docs/`

Prompt:
> Do Phase 10. Help me test failure handling end to end: simulate an API outage, show retries and logs, then recovery. Tell me which screenshots to take.

## Phase 11 - Analysis SQL (DONE)
Results (full load, 9,993 fact rows): yearly sales 2014 483,966.13 / 2015 470,532.51 (-2.8%) / 2016 609,205.60 (+29.5%) / 2017 733,215.26 (+20.4%); West leads (725,457.82, margin 14.9%), Central weakest margin (7.9%); discounts above 20% lose money (-15.3% / -40.7% / -122.6% margin); holiday days average 2,457.80 vs 1,839.86 on other days. Also fixed in this phase: etl/config.py now reuses one database engine per process (backfill had hit 'Too many connections'). `python -m etl.backfill` loads all 1,207 remaining days in about 9 minutes.
Steps: load every day first with `python -m etl.backfill` (about 30-40 min, resumable with --start), then run sql/03_analysis_queries.sql. Checkpoint after the full load: 9,993 fact rows, total sales 2,296,919.4883, yearly sales 2014 483,966.13 / 2015 470,532.51 / 2016 609,205.60 / 2017 733,215.26.
- [x] 6-8 queries (MySQL syntax): monthly trend, top 10 products, region performance, category split, holiday vs non-holiday sales

Prompt:
> Do Phase 11. Write sql/03_analysis_queries.sql in MySQL syntax, run the queries, and explain each result in one line.

## Phase 12 - Power BI dashboard (I build it, Claude guides)
Notes: guide in powerbi/dashboard_guide.md. Still to do by hand: save the final unfiltered screenshot as docs/powerbi_dashboard.png and tick the last box.
- [x] Connect Power BI Desktop to MySQL (the server is on the same Windows machine; install the MySQL connector Power BI asks for)
- [x] Import the 5 warehouse tables; confirm the star-shaped relationships
- [x] Measures: Total Sales, Total Profit, Total Orders, Sales YoY %
- [x] Visuals: sales trend, top products, regional performance, KPI cards, slicers (year, category)
- [x] Screenshot saved to `docs/`

Prompt:
> Do Phase 12 as a guide. Give me step-by-step instructions to connect Power BI Desktop (Windows) to my MySQL database retail_dwh, the DAX measures, and a dashboard layout with 4-6 visuals.

## Phase 13 - README + publish
- [x] README: problem, architecture diagram (Mermaid), star schema ER diagram, how to run, DAG screenshot, validation checks, error handling, dashboard screenshots
- [x] Push to GitHub; add the link and resume entry (see RESUME_ENTRY.md)

Prompt:
> Do Phase 13. Write README.md with a Mermaid architecture diagram, the star schema, how to run, the DAG explanation, validation checks and error-handling design.
