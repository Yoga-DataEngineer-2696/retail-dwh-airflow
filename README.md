# Retail Sales Data Warehouse with Airflow-Orchestrated ETL

An automated, end-to-end data pipeline. Daily retail sales files and a public holidays API are cleaned,
validated and loaded into a **MySQL star schema** by an **Apache Airflow** DAG, and a **Power BI** dashboard
reads the result.

![Power BI dashboard](docs/powerbi_dashboard.png)

## What it does
1. **Extracts** one day of sales (CSV) and the public holidays for that year (REST API, no key needed).
2. **Transforms** with pandas: trims text, fixes types, derives unit price, drops duplicate order lines,
   builds four dimensions and the fact table.
3. **Validates** before anything is written: nulls, duplicate keys, referential integrity, value ranges and
   row-count reconciliation. A failed check stops the run.
4. **Loads** idempotently into MySQL (dimensions first, then the fact table) and writes one audit row per step.
5. **Orchestrates** it daily with Airflow: parallel extracts, retries with backoff, skip logic, backfills.
6. **Serves** a Power BI dashboard: sales trend, top products, regional performance, category split.

## Results (all 1,237 daily files, 2014-01-03 to 2017-12-30)
| Measure | Value |
|---|---|
| Source rows / fact rows | 9,994 / 9,993 (1 duplicate order line removed and logged) |
| Total sales / profit | $2,296,919.49 / $286,409.08 (12.5% margin) |
| Orders / customers | 5,009 / 793 |
| Sales by year | 2014 $483,966 - 2015 $470,533 (-2.8%) - 2016 $609,206 (+29.5%) - 2017 $733,215 (+20.4%) |
| Full backfill | 1,207 days in about 9 minutes (`python -m etl.backfill`) |
| Tests | 59 pytest tests, no database or internet needed |

Findings from `sql/03_analysis_queries.sql`: sales peak in September, November and December every year; the
West region has the best margin (14.9%) and Central the weakest (7.9%); discounts above 20% turn profit negative
(-15% to -123% margin); holiday days average about a third more sales than other days.

## Architecture
```mermaid
flowchart LR
    CSV["Daily sales files<br/>data/incoming/sales_YYYY-MM-DD.csv"]
    API["Nager.Date public holidays API"]
    subgraph DAG["Airflow DAG retail_dwh_daily"]
        direction LR
        EC[extract_csv]
        EA[extract_api]
        TR[transform]
        VA[validate]
        LD[load_dimensions]
        LF[load_fact]
        PL[post_load_checks]
        EC --> TR
        EA --> TR
        TR --> VA --> LD --> LF --> PL
    end
    STG[("data/staging<br/>files between tasks")]
    DWH[("MySQL retail_dwh<br/>star schema")]
    AUD[("audit_pipeline_runs")]
    BI["Power BI dashboard"]
    CSV --> EC
    API --> EA
    DAG -. "files" .-> STG
    LD --> DWH
    LF --> DWH
    DAG -. "one row per step" .-> AUD
    DWH --> BI
```

## Star schema
```mermaid
erDiagram
    DIM_DATE ||--o{ FACT_SALES : date_key
    DIM_PRODUCT ||--o{ FACT_SALES : product_key
    DIM_CUSTOMER ||--o{ FACT_SALES : customer_key
    DIM_REGION ||--o{ FACT_SALES : region_key
    FACT_SALES {
        bigint sales_key PK
        int row_id UK
        int date_key FK
        int product_key FK
        int customer_key FK
        int region_key FK
        varchar order_id
        int quantity
        decimal unit_price
        decimal discount
        decimal sales_amount
        decimal profit
    }
    DIM_DATE {
        int date_key PK
        date full_date UK
        tinyint is_holiday
        varchar holiday_name
    }
    DIM_PRODUCT {
        int product_key PK
        varchar product_id
        varchar product_name
        varchar category
        varchar sub_category
    }
    DIM_CUSTOMER {
        int customer_key PK
        varchar customer_id UK
        varchar customer_name
        varchar segment
    }
    DIM_REGION {
        int region_key PK
        varchar country
        varchar state
        varchar city
        varchar region
    }
```
- Dimensions use integer surrogate keys (created by MySQL at load time) and keep the business key.
- `dim_product` is keyed by the pair (`product_id`, `product_name`), because 32 product IDs appear with more
  than one name in the source data.
- `fact_sales` has one row per order line and is unique on `row_id` (the source row number).
- `dim_date` has every day of each year (continuous, for time intelligence) with `is_holiday` / `holiday_name`
  from the API (nationwide holidays only).
- Supporting tables: `stg_sales_clean` (clean copy of each day's load) and `audit_pipeline_runs`
  (run date, step, rows in/out, status, message).

## The Airflow DAG: `retail_dwh_daily`
`extract_csv` and `extract_api` run in parallel, then `transform` -> `validate` -> `load_dimensions` ->
`load_fact` -> `post_load_checks`.

![DAG runs](docs/airflow_dag_runs.png)

- **Which day does a run process?** Its logical date: the run for 2016-09-05 reads `sales_2016-09-05.csv`.
  A manual run can also pass `{"run_date": "YYYY-MM-DD"}`.
- **`catchup=False`** on purpose: with a 2014 start date, un-pausing would create about 1,460 runs at once.
  Past days are loaded explicitly with `airflow backfill create ... --max-active-runs 1`.
- **`max_active_runs=1`** and `--max-active-runs 1` on backfills: days load one at a time, never in parallel.
- **Retries:** 3, with exponential backoff and jitter (waits of roughly 1-2, 2-4 and 4-8 minutes).
- **Fail fast:** errors that retrying cannot fix (validation failures, a 4xx API answer, bad data) fail the task
  immediately instead of retrying.
- **No sales that day:** `extract_csv` ends as *skipped* and so do the tasks after it; the run still counts as a success.
- Tasks pass data as files in `data/staging/`, never through XCom. The DAG file only calls plain functions in
  `etl/`, which are tested without Airflow.

## Data quality checks (`etl/validate.py`)
All five run on every day, all problems are reported together, and nothing is loaded if any fails.
1. No nulls in key columns, quantity, amounts and dates.
2. No duplicate business keys in the dimensions and no duplicate `row_id` in the fact table.
3. Referential integrity: every fact row's product, customer, region and date exists in its dimension.
4. Values: quantity > 0, sales >= 0, discount between 0 and 1, every row dated on the run date.
5. Row counts reconcile: rows in - duplicates dropped = rows in the fact table; removed rows are named in the log.

After loading, `post_load_checks` compares MySQL with the files (row count, sales total, no orphan keys).

## Error handling and recovery
- **API:** timeout, status-code checks, retries on timeouts / connection errors / 5xx / 429 (waits 1s, 2s, 4s),
  immediate failure on other 4xx, clear errors for empty or invalid JSON. Each year is cached in
  `data/staging/holidays_YYYY.json`, so a cached year survives an API outage.
- **Idempotent loads:** dimensions are upserted on their business keys (`ON DUPLICATE KEY UPDATE`), the fact table
  on `row_id`; each load step is one transaction. Running a day twice changes no row counts (proved by comparing
  table counts and key checksums before and after a re-run).
- **Safety net:** if the database already holds extra rows for a day, the load fails and rolls back instead of
  keeping them silently.
- **Audit trail:** every step writes a SUCCESS, SKIPPED or FAILED row to `audit_pipeline_runs`.
- **Failure demo** (`docs/failure_recovery_demo.md`): the API was broken on purpose; the task failed, waited and
  retried, nothing was loaded, and after the fix the next retry recovered the run with no manual cleanup.

| Task waiting for a retry | Its log | Recovered run |
|---|---|---|
| ![retry](docs/airflow_failure_retry_graph.png) | ![log](docs/airflow_failure_log.png) | ![recovered](docs/airflow_recovered_run.png) |

## How to run
Requirements: Python 3.11+, MySQL 8, Airflow 3.4 (Linux or WSL), Power BI Desktop (Windows).

```bash
git clone https://github.com/Yoga-DataEngineer-2696/retail-dwh-airflow.git && cd retail-dwh-airflow
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env            # fill in the MySQL settings; never commit .env
```
1. **Database** (as a MySQL admin): run `sql/01_create_database.sql`, then create the project user
   (statements are in that file's comments), then `python -m etl.run_sql sql/02_create_tables.sql`.
2. **Data:** put the Superstore sales CSV at `data/raw/superstore.csv` (it is not in the repo), then
   `python -m etl.split_daily` to create the 1,237 daily files in `data/incoming/`.
3. **One day:** `python -m etl.run_once --date 2016-09-05` (prints the audit rows; exit code 1 on failure).
4. **Everything:** `python -m etl.backfill` (stops at the first failed day and tells you how to resume).
5. **Tests:** `pytest`
6. **Analysis:** run `sql/03_analysis_queries.sql` in MySQL.
7. **Airflow** (separate venv, official constraints file):
   ```bash
   python3 -m venv .venv-airflow && source .venv-airflow/bin/activate
   AIRFLOW_VERSION=3.4.0
   PYTHON_VERSION="$(python --version | cut -d ' ' -f 2 | cut -d '.' -f 1-2)"
   pip install "apache-airflow==${AIRFLOW_VERSION}" -r requirements.txt \
     --constraint "https://raw.githubusercontent.com/apache/airflow/constraints-${AIRFLOW_VERSION}/constraints-${PYTHON_VERSION}.txt"
   source scripts/airflow_env.sh && airflow standalone        # UI on http://localhost:8080
   airflow dags unpause retail_dwh_daily
   airflow dags trigger retail_dwh_daily --logical-date 2016-09-08T00:00:00+00:00
   airflow backfill create --dag-id retail_dwh_daily --from-date 2016-09-12 --to-date 2016-09-16 --max-active-runs 1
   ```
8. **Dashboard:** follow `powerbi/dashboard_guide.md` (connector, relationships, DAX measures, layout).

## Project layout
```
dags/retail_dwh_dag.py      the Airflow DAG (calls the functions below)
etl/                        extract_csv, extract_api, transform, validate, load, pipeline, run_once, backfill, ...
sql/                        01 create database, 02 create tables, 03 analysis queries
tests/                      59 pytest tests (transform, validation, extract, API with mocked responses)
scripts/airflow_env.sh      sets up the Airflow environment
powerbi/dashboard_guide.md  step-by-step dashboard build and DAX measures
docs/                       screenshots and the failure/recovery demo guide
```

## Design decisions
- **Business keys through the pipeline, surrogate keys at load.** Transform and validation work with business keys;
  MySQL creates the integer keys and the load step looks them up. Keys stay stable across days.
- **ELT-style staging by files.** Files in `data/staging/` make every task re-runnable and every step inspectable.
- **One database connection pool per process.** An early version created a new pool per query and exhausted MySQL's
  connection limit during the long backfill; the engine is now created once and reused.

## Possible next steps
Docker Compose setup, CI running the tests, alerts on failed runs, slowly changing dimensions for products,
incremental refresh in Power BI, and a data-quality report page in the dashboard.

## Credits
Superstore retail sales sample dataset; public holidays from [Nager.Date](https://date.nager.at).
