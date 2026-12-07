# Project Plan - Retail Sales Data Warehouse with Airflow-Orchestrated ETL

Current phase: **Phase 2**

Copy the prompt under each phase into Claude Code. Finish, test, commit, then move on.

---

## Phase 0 - Data + design (DONE)
Decisions: dataset = Superstore (`superstore.csv_` -> `data/raw/superstore.csv`, read with latin-1); API = Nager.Date public holidays (test 2014-2017 coverage in Phase 4, fallback Frankfurter); fact key = (order_id, source_row_id); product name conflicts = latest wins; drop + log the 1 identical-except-Row-ID duplicate; no ship date/mode for now.
- [x] Choose a retail sales CSV with orders, products, customers and location columns
- [x] Choose a free public API for enrichment (public holidays for dim_date is a good fit)
- [x] Agree on star schema, staging and audit tables

Prompt:
> Read CLAUDE.md and PROJECT_PLAN.md. Inspect the CSV in data/raw/ and list columns and data problems. Suggest 2-3 free public APIs (no payment) that can enrich this data, checking current docs. Then propose the final star schema mapping. No code yet.

## Phase 1 - Repo setup (DONE)
- [x] Folder structure, .gitignore, .env.example, requirements.txt, git init

Prompt:
> Do Phase 1. Create the folder structure from CLAUDE.md, .gitignore (.env, .venv, data, logs), .env.example, requirements.txt, and make the first commit.

## Phase 2 - PostgreSQL + schema
- [ ] Run PostgreSQL in WSL (or Docker)
- [ ] Create schemas (dwh, staging, audit) and tables with PKs, FKs, indexes

Prompt:
> Do Phase 2. Give me steps to run PostgreSQL in WSL, write sql/01_create_schemas.sql and sql/02_create_tables.sql for the design in CLAUDE.md, and show how to verify the tables.

## Phase 3 - Simulate daily files
- [ ] Script that splits the raw CSV into daily files in `data/incoming/`

Prompt:
> Do Phase 3. Write a small script that splits the raw CSV by order date into data/incoming/sales_YYYY-MM-DD.csv. Run it and show how many files were created.

## Phase 4 - Extract (CSV + API)
- [ ] extract_csv.py reads one day's file
- [ ] extract_api.py with timeout, status checks, retries, invalid-JSON handling, logging

Prompt:
> Do Phase 4. Write extract_csv.py and extract_api.py. Run both and show row counts and logs. Then simulate an API failure (wrong URL) and show how it is handled.

## Phase 5 - Transform
- [ ] Clean types, text, nulls, duplicates
- [ ] Build dim_date (with holiday info), dim_product, dim_customer, dim_region and fact_sales with surrogate keys

Prompt:
> Do Phase 5. Write transform.py to clean the data and build the 4 dimensions and fact_sales. Show first 5 rows and row counts of each.

## Phase 6 - Validation
- [ ] validate.py: nulls, duplicates, referential integrity, value checks, row reconciliation

Prompt:
> Do Phase 6. Write validate.py with the checks in CLAUDE.md. Test it by deliberately breaking a copy of the data (null key, orphan product_key) and show it catches both.

## Phase 7 - Load (idempotent) + audit
- [ ] load.py: dimensions first, then fact
- [ ] Write results to `audit.pipeline_runs`
- [ ] Re-running the same day keeps row counts unchanged

Prompt:
> Do Phase 7. Write load.py using SQLAlchemy and my .env settings, with idempotent loads and audit logging. Run the same day twice and prove the row counts do not change.

## Phase 8 - Run by hand + tests
- [ ] `etl/run_once.py --date YYYY-MM-DD` runs the whole flow
- [ ] pytest tests for transform, validation, and API error handling (mocked responses)

Prompt:
> Do Phase 8. Add run_once.py and pytest tests, including mocked API failures. Run the tests and show the result.

## Phase 9 - Airflow DAG
- [ ] Install Airflow locally (WSL or Docker)
- [ ] DAG `retail_dwh_daily` with parallel extracts, dependencies, retries, schedule
- [ ] Trigger a run and see it succeed in the UI
- [ ] Backfill several past days

Prompt:
> Do Phase 9. Give me current, working steps to install and run Airflow locally in WSL (or Docker), then write the DAG from CLAUDE.md that calls my etl/ functions. Tell me how to trigger it, backfill past days, and check logs in the UI.

## Phase 10 - Failure + recovery demo
- [ ] Break the API on purpose; confirm retries and clean failure
- [ ] Fix it; next run recovers without manual cleanup
- [ ] Screenshots of the DAG graph, a retried task and logs saved in `docs/`

Prompt:
> Do Phase 10. Help me test failure handling end to end: simulate an API outage, show retries and logs, then recovery. Tell me which screenshots to take.

## Phase 11 - Analysis SQL
- [ ] 6-8 queries: monthly trend, top 10 products, region performance, category split, holiday vs non-holiday sales

Prompt:
> Do Phase 11. Write sql/03_analysis_queries.sql, run the queries, and explain each result in one line.

## Phase 12 - Power BI dashboard (I build it, Claude guides)
- [ ] Connect Power BI Desktop to PostgreSQL
- [ ] Import the 5 warehouse tables; confirm the star-shaped relationships
- [ ] Measures: Total Sales, Total Profit, Total Orders, Sales YoY %
- [ ] Visuals: sales trend, top products, regional performance, KPI cards, slicers (year, category)
- [ ] Screenshot saved to `docs/`

Prompt:
> Do Phase 12 as a guide. Give me step-by-step instructions to connect Power BI Desktop (Windows) to my PostgreSQL warehouse running in WSL, the DAX measures, and a dashboard layout with 4-6 visuals.

## Phase 13 - README + publish
- [ ] README: problem, architecture diagram (Mermaid), star schema ER diagram, how to run, DAG screenshot, validation checks, error handling, dashboard screenshots
- [ ] Push to GitHub; add the link and resume entry (see RESUME_ENTRY.md)

Prompt:
> Do Phase 13. Write README.md with a Mermaid architecture diagram, the star schema, how to run, the DAG explanation, validation checks and error-handling design.
