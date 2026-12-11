# Source this file before using Airflow:   source scripts/airflow_env.sh
# It activates the Airflow venv and tells Airflow where this project's DAGs and code are.
# (Database passwords stay in .env, which etl/config.py reads. Nothing secret is set here.)
PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

source "$PROJECT_DIR/.venv-airflow/bin/activate"
export AIRFLOW_HOME="$HOME/airflow"                      # Airflow's own files (config, SQLite db, logs)
export AIRFLOW__CORE__DAGS_FOLDER="$PROJECT_DIR/dags"    # our DAG lives in this repo
export AIRFLOW__CORE__LOAD_EXAMPLES=False                # hide Airflow's demo DAGs
export PYTHONPATH="$PROJECT_DIR${PYTHONPATH:+:$PYTHONPATH}"   # lets the DAG tasks import etl.*

echo "Airflow environment ready (AIRFLOW_HOME=$AIRFLOW_HOME, DAGs=$AIRFLOW__CORE__DAGS_FOLDER)"
