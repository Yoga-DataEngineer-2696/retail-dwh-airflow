# Failure + recovery demo (Phase 10)

Goal: break the holiday API on purpose, watch Airflow retry and fail cleanly, fix it, and see the
pipeline recover with no manual database cleanup.

How the break works: every task process reads `.env`, so adding `HOLIDAY_API_BASE_URL=http://127.0.0.1:9`
(a dead address) breaks the API step without restarting Airflow. Removing the line fixes it.
The demo day must be in a year whose holidays are NOT cached in `data/staging/` (a cached year
hides the outage on purpose). Year 2017 is not cached until the first successful run.

## Before you start
- Terminal 1: `source scripts/airflow_env.sh && airflow standalone` (running, DAG un-paused).
- Terminal 2: `cd ~/projects/retail-dwh-airflow && source scripts/airflow_env.sh`
- `ls data/staging | grep holidays` must NOT list `holidays_2017.json`.
- `grep HOLIDAY_API_BASE_URL .env` must not show `127.0.0.1:9`.

## A. Break it, then fix it while Airflow is retrying (about 5 minutes)
1. Break: `echo 'HOLIDAY_API_BASE_URL=http://127.0.0.1:9' >> .env`
2. Trigger: `airflow dags trigger retail_dwh_daily --logical-date 2017-12-30T00:00:00+00:00`
3. After about 30 seconds, open the run in the UI. `extract_csv` is green, `extract_api` is waiting
   for a retry, and the tasks after it have not started.
   Screenshot 1: the run's graph -> `docs/airflow_failure_retry_graph.png`
   Screenshot 2: `extract_api` -> Logs (attempt 1) showing the failed attempts, the waits and
   `ApiUnavailableError` -> `docs/airflow_failure_log.png`
4. Check nothing was loaded and the failure was recorded (MySQL):
   `SELECT step, status FROM retail_dwh.audit_pipeline_runs WHERE run_date='2017-12-30' ORDER BY run_id;`
   -> `extract_csv SUCCESS`, `extract_api FAILED`.
   `SELECT COUNT(*) FROM retail_dwh.fact_sales WHERE date_key=20171230;` -> 0
5. Fix: `sed -i '/^HOLIDAY_API_BASE_URL=/d' .env` then `grep HOLIDAY_API_BASE_URL .env` (prints nothing).
6. Wait for the next automatic retry (1 to 2 minutes after the failure). The run turns green by itself.
   Screenshot 3: the green run, with `extract_api` showing "Try number 2" -> `docs/airflow_recovered_run.png`
7. Check: the audit table now also has `extract_api SUCCESS` and all later steps, and
   `fact_sales` has 7 rows for 20171230 (sales 713.7900).

## B. Let every retry fail, then clear the task (optional, about 11 minutes)
Airflow waits 1-2, 2-4, then 4-8 minutes between the 4 attempts (it adds random jitter).
1. Reset the demo: `rm data/staging/holidays_2017.json` (just a downloaded copy, fetched again when needed).
2. Break it again (step A1) and trigger another day: `airflow dags trigger retail_dwh_daily --logical-date 2017-12-29T00:00:00+00:00`
3. After about 11 minutes the run is red: `extract_api` failed 4 times, the tasks after it are "upstream failed".
   Screenshot: `docs/airflow_failed_run.png`
4. Fix `.env` (step A5). Then in the UI open `extract_api` -> Clear task (keep "Downstream" ticked),
   or from the terminal:
   `airflow tasks clear retail_dwh_daily -t extract_api -s 2017-12-29 -e 2017-12-29 -d -y`
5. The run restarts from the failed task and turns green (`extract_api` try 5). No data cleanup is needed,
   because every step is safe to re-run.

## When you are done
`grep HOLIDAY_API_BASE_URL .env` must not show `127.0.0.1:9`, or every later run will fail.
