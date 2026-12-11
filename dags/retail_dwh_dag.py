"""Daily retail sales load: CSV + holidays API -> clean -> validate -> MySQL star schema.

The DAG only calls the plain functions in etl/pipeline.py and etl/load.py (those are tested
without Airflow). Data moves between tasks as files in data/staging/, never through XCom.
Every task is safe to re-run: a re-run of a day changes no row counts.

Which day does a run process?  The run's logical date. A run for 2016-09-05 reads
data/incoming/sales_2016-09-05.csv. For a manual run you can instead pass the config
{"run_date": "2016-09-05"}.
"""
from datetime import date, timedelta

import pendulum
from airflow.sdk import dag, get_current_context, task
from airflow.sdk.exceptions import AirflowFailException, AirflowSkipException


def _run_date() -> date:
    """The day this run should process."""
    context = get_current_context()
    conf = context["dag_run"].conf or {}
    if conf.get("run_date"):
        return date.fromisoformat(conf["run_date"])
    logical_date = context.get("logical_date")
    if logical_date is None:
        raise AirflowFailException('no logical date: trigger with a logical date or config {"run_date": "YYYY-MM-DD"}')
    return logical_date.date()


def _call(step):
    """Run one pipeline step. Errors that retrying cannot fix fail at once (no 3 pointless retries);
    everything else (API down, database unreachable, ...) raises normally so Airflow retries it."""
    from etl.extract_api import ApiClientError, ApiDataError
    from etl.load import LoadError
    from etl.validate import ValidationError
    try:
        return step(_run_date())
    except (ValidationError, ApiClientError, ApiDataError, LoadError, ValueError, FileNotFoundError) as exc:
        raise AirflowFailException(f"{type(exc).__name__}: {exc}") from exc


@dag(
    dag_id="retail_dwh_daily",
    schedule="@daily",
    start_date=pendulum.datetime(2014, 1, 1, tz="UTC"),
    # catchup=False on purpose: with catchup=True and a 2014 start date, un-pausing would create
    # about 1,460 runs at once. We backfill chosen date ranges explicitly instead (see README).
    catchup=False,
    max_active_runs=1,                 # one day at a time: no two runs touch the warehouse together
    is_paused_upon_creation=True,      # nothing runs until you press play or trigger it
    default_args={
        "retries": 3,
        "retry_delay": timedelta(minutes=1),
        "retry_exponential_backoff": True,         # waits grow: ~1, 2, 4 minutes
        "max_retry_delay": timedelta(minutes=10),
    },
    tags=["retail", "dwh"],
    doc_md=__doc__,
)
def retail_dwh_daily():

    @task(task_id="extract_csv")
    def extract_csv_task():
        from etl.pipeline import step_extract_csv
        result = _call(step_extract_csv)
        if result.status == "SKIPPED":          # no sales file that day: skip everything after this
            raise AirflowSkipException(result.message)

    @task(task_id="extract_api")
    def extract_api_task():
        from etl.pipeline import step_extract_api
        _call(step_extract_api)

    @task(task_id="transform")
    def transform_task():
        from etl.pipeline import step_transform
        _call(step_transform)

    @task(task_id="validate")
    def validate_task():
        from etl.pipeline import step_validate
        _call(step_validate)

    @task(task_id="load_dimensions")
    def load_dimensions_task():
        from etl.load import load_dimensions
        _call(load_dimensions)

    @task(task_id="load_fact")
    def load_fact_task():
        from etl.load import load_fact
        _call(load_fact)

    @task(task_id="post_load_checks")
    def post_load_checks_task():
        from etl.load import post_load_checks
        _call(post_load_checks)

    [extract_csv_task(), extract_api_task()] >> transform_task() >> validate_task() \
        >> load_dimensions_task() >> load_fact_task() >> post_load_checks_task()


retail_dwh_daily()
