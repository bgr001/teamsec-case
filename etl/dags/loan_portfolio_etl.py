"""
DAG: loan_portfolio_etl
Orchestrates the full ETL pipeline:
  1. extract   – read CSV files (or core-banking API)
  2. validate  – data quality checks
  3. transform – standardise, derive fields
  4. load_pg   – upsert into PostgreSQL
  5. load_ch   – push aggregates to ClickHouse
  6. snapshot  – write daily portfolio snapshot
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta

from airflow import DAG
from airflow.operators.python import PythonOperator, BranchPythonOperator
from airflow.operators.empty import EmptyOperator
from airflow.utils.trigger_rule import TriggerRule

from etl_tasks import (
    extract,
    validate,
    transform,
    load_postgres,
    load_clickhouse,
    write_snapshot,
    notify_dq_failure,
)

log = logging.getLogger(__name__)

DEFAULT_ARGS = {
    "owner": "data-team",
    "depends_on_past": False,
    "retries": 2,
    "retry_delay": timedelta(minutes=5),
    "email_on_failure": True,
    "email": ["data-alerts@bank.internal"],
}

with DAG(
    dag_id="loan_portfolio_etl",
    default_args=DEFAULT_ARGS,
    description="Daily loan portfolio ETL: CSV → PostgreSQL → ClickHouse",
    schedule_interval="0 3 * * *",          # 03:00 every day
    start_date=datetime(2025, 1, 1),
    catchup=False,
    max_active_runs=1,
    tags=["loan", "etl", "portfolio"],
) as dag:

    # ── Stage 1: Extract ────────────────────────────────────────

    extract_retail_credit = PythonOperator(
        task_id="extract_retail_credit",
        python_callable=extract.extract_csv,
        op_kwargs={
            "source_path": "/data/sources/retail_credit_masked.csv",
            "dataset": "retail_credit",
        },
    )

    extract_commercial_credit = PythonOperator(
        task_id="extract_commercial_credit",
        python_callable=extract.extract_csv,
        op_kwargs={
            "source_path": "/data/sources/commercial_credit_masked.csv",
            "dataset": "commercial_credit",
        },
    )

    extract_retail_payments = PythonOperator(
        task_id="extract_retail_payments",
        python_callable=extract.extract_csv,
        op_kwargs={
            "source_path": "/data/sources/retail_payment_plan_masked.csv",
            "dataset": "retail_payments",
        },
    )

    extract_commercial_payments = PythonOperator(
        task_id="extract_commercial_payments",
        python_callable=extract.extract_csv,
        op_kwargs={
            "source_path": "/data/sources/commercial_payment_plan_masked.csv",
            "dataset": "commercial_payments",
        },
    )

    # ── Stage 2: Validate ───────────────────────────────────────

    validate_retail = PythonOperator(
        task_id="validate_retail",
        python_callable=validate.run_dq_checks,
        op_kwargs={"segment": "retail"},
    )

    validate_commercial = PythonOperator(
        task_id="validate_commercial",
        python_callable=validate.run_dq_checks,
        op_kwargs={"segment": "commercial"},
    )

    def branch_on_dq(**ctx) -> str:
        """Halt pipeline if critical DQ failures; continue on warnings."""
        ti = ctx["ti"]
        retail_issues    = ti.xcom_pull(task_ids="validate_retail",    key="critical_count") or 0
        commercial_issues = ti.xcom_pull(task_ids="validate_commercial", key="critical_count") or 0
        if retail_issues > 0 or commercial_issues > 0:
            log.warning("Critical DQ issues detected – routing to notify_dq_failure")
            return "notify_dq_failure"
        return "transform_retail"

    branch_dq = BranchPythonOperator(
        task_id="branch_dq",
        python_callable=branch_on_dq,
    )

    notify_dq = PythonOperator(
        task_id="notify_dq_failure",
        python_callable=notify_dq_failure.send_alert,
    )

    # ── Stage 3: Transform ──────────────────────────────────────

    transform_retail = PythonOperator(
        task_id="transform_retail",
        python_callable=transform.transform_loans,
        op_kwargs={"segment": "retail"},
    )

    transform_commercial = PythonOperator(
        task_id="transform_commercial",
        python_callable=transform.transform_loans,
        op_kwargs={"segment": "commercial"},
    )

    transform_retail_payments = PythonOperator(
        task_id="transform_retail_payments",
        python_callable=transform.transform_payments,
        op_kwargs={"segment": "retail"},
    )

    transform_commercial_payments = PythonOperator(
        task_id="transform_commercial_payments",
        python_callable=transform.transform_payments,
        op_kwargs={"segment": "commercial"},
    )

    # ── Stage 4: Load PostgreSQL ────────────────────────────────

    load_loans_pg = PythonOperator(
        task_id="load_loans_pg",
        python_callable=load_postgres.upsert_loans,
    )

    load_payments_pg = PythonOperator(
        task_id="load_payments_pg",
        python_callable=load_postgres.upsert_payments,
    )

    load_dq_pg = PythonOperator(
        task_id="load_dq_results_pg",
        python_callable=load_postgres.write_dq_results,
    )

    # ── Stage 5: Load ClickHouse ────────────────────────────────

    load_ch = PythonOperator(
        task_id="load_clickhouse",
        python_callable=load_clickhouse.sync_to_clickhouse,
    )

    # ── Stage 6: Snapshot ───────────────────────────────────────

    snapshot = PythonOperator(
        task_id="write_daily_snapshot",
        python_callable=write_snapshot.create_snapshot,
    )

    done = EmptyOperator(
        task_id="pipeline_complete",
        trigger_rule=TriggerRule.NONE_FAILED_MIN_ONE_SUCCESS,
    )

    # ── Dependencies ────────────────────────────────────────────

    [extract_retail_credit, extract_commercial_credit] >> validate_retail
    [extract_retail_credit, extract_commercial_credit] >> validate_commercial
    [validate_retail, validate_commercial] >> branch_dq

    branch_dq >> notify_dq >> done

    branch_dq >> transform_retail
    branch_dq >> transform_commercial

    extract_retail_payments   >> transform_retail_payments
    extract_commercial_payments >> transform_commercial_payments

    [transform_retail, transform_commercial] >> load_loans_pg
    [transform_retail_payments, transform_commercial_payments] >> load_payments_pg

    load_loans_pg >> load_dq_pg
    [load_loans_pg, load_payments_pg] >> load_ch
    load_ch >> snapshot >> done
