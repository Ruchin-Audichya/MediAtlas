from __future__ import annotations

from datetime import datetime, timedelta

from airflow import DAG
from airflow.providers.postgres.operators.postgres import PostgresOperator


DEFAULT_ARGS = {
    "owner": "mediatlas",
    "depends_on_past": False,
    "retries": 2,
    "retry_delay": timedelta(minutes=3),
}


with DAG(
    dag_id="mediatlas_warehouse_layers",
    default_args=DEFAULT_ARGS,
    start_date=datetime(2026, 1, 1),
    schedule="*/30 * * * *",
    catchup=False,
    tags=["mediatlas", "warehouse", "features"],
) as dag:
    create_schema = PostgresOperator(
        task_id="create_warehouse_schema",
        postgres_conn_id="mediatlas_postgres",
        sql="/opt/airflow/sql/001_warehouse_schema.sql",
    )

    clean_inventory = PostgresOperator(
        task_id="clean_inventory_daily",
        postgres_conn_id="mediatlas_postgres",
        sql="/opt/airflow/transformations/clean_inventory.sql",
    )

    feature_generation = PostgresOperator(
        task_id="generate_demand_features",
        postgres_conn_id="mediatlas_postgres",
        sql="/opt/airflow/transformations/feature_generation.sql",
    )

    create_schema >> clean_inventory >> feature_generation
