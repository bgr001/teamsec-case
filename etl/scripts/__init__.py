"""
etl_tasks package
-----------------
Contains the callable task functions imported by the Airflow DAG.
This file is mounted into /opt/airflow/dags/etl_tasks/ inside the container
so Airflow can resolve `from etl_tasks import extract, validate, ...`
"""
from . import extract
from . import validate
from . import transform
from . import load_postgres
from . import load_clickhouse
from . import write_snapshot
from . import notify_dq_failure

__all__ = [
    "extract",
    "validate",
    "transform",
    "load_postgres",
    "load_clickhouse",
    "write_snapshot",
    "notify_dq_failure",
]
