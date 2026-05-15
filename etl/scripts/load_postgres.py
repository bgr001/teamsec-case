"""
Load task: upsert clean parquet data into PostgreSQL using COPY + ON CONFLICT.
Uses chunked inserts and server-side COPY for performance.
"""

from __future__ import annotations

import io
import json
import logging
import os
from datetime import date
from pathlib import Path

import pandas as pd
import psycopg2
from psycopg2.extras import execute_values

log = logging.getLogger(__name__)

STAGING_DIR = Path(os.environ.get("STAGING_DIR", "/data/staging"))
PG_DSN       = os.environ["POSTGRES_DSN"]   # e.g. "host=... dbname=... user=... password=..."


def _get_conn():
    return psycopg2.connect(PG_DSN)


# ── Loans ─────────────────────────────────────────────────────────────────────

LOAN_COLS = [
    "loan_account_number", "customer_id", "customer_type", "loan_segment",
    "loan_status_code", "loan_status_flag", "days_past_due", "loan_product_type",
    "loan_start_date", "final_maturity_date", "first_payment_date", "loan_closing_date",
    "original_loan_amount", "outstanding_principal_balance",
    "nominal_interest_rate", "total_interest_amount",
    "kkdf_rate", "kkdf_amount", "bsmv_rate", "bsmv_amount",
    "total_installment_count", "outstanding_installment_count", "paid_installment_count",
    "grace_period_months", "installment_frequency",
    "insurance_included", "customer_district_code", "customer_province_code",
    "customer_region_code", "sector_code", "internal_credit_rating",
    "default_probability", "risk_class", "customer_segment",
    "internal_rating", "external_rating",
]

UPSERT_LOANS_SQL = f"""
INSERT INTO loans ({', '.join(LOAN_COLS)})
VALUES %s
ON CONFLICT (loan_account_number)
DO UPDATE SET
    {', '.join(f'{c} = EXCLUDED.{c}' for c in LOAN_COLS if c != 'loan_account_number')},
    updated_at = NOW()
"""


def upsert_loans(**ctx) -> None:
    conn = _get_conn()
    total_inserted = 0
    try:
        cur = conn.cursor()
        for segment in ("retail", "commercial"):
            path = STAGING_DIR / f"{segment}_credit_clean.parquet"
            if not path.exists():
                log.warning("Clean file not found: %s – skipping", path)
                continue

            df = pd.read_parquet(path)

            # Align to DB columns
            for col in LOAN_COLS:
                if col not in df.columns:
                    df[col] = None

            chunk_size = 2000
            for start in range(0, len(df), chunk_size):
                chunk = df.iloc[start : start + chunk_size]
                rows  = [tuple(r) for r in chunk[LOAN_COLS].itertuples(index=False, name=None)]
                execute_values(cur, UPSERT_LOANS_SQL, rows, page_size=chunk_size)
                total_inserted += len(rows)
                log.debug("[LOAD-PG] loans/%s: upserted rows %d–%d", segment, start, start + len(rows))

        conn.commit()
        log.info("[LOAD-PG] Total loans upserted: %d", total_inserted)
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ── Payment Plans ─────────────────────────────────────────────────────────────

PP_COLS = [
    "loan_account_number", "loan_segment", "installment_number",
    "scheduled_payment_date", "actual_payment_date",
    "installment_amount", "principal_component",
    "interest_component", "kkdf_component", "bsmv_component",
    "installment_status", "remaining_principal",
    "remaining_interest", "remaining_kkdf", "remaining_bsmv",
]

UPSERT_PP_SQL = f"""
INSERT INTO payment_plans ({', '.join(PP_COLS)})
VALUES %s
ON CONFLICT (loan_account_number, installment_number)
DO UPDATE SET
    actual_payment_date  = EXCLUDED.actual_payment_date,
    installment_status   = EXCLUDED.installment_status,
    remaining_principal  = EXCLUDED.remaining_principal,
    remaining_interest   = EXCLUDED.remaining_interest
"""


def upsert_payments(**ctx) -> None:
    conn = _get_conn()
    total_inserted = 0
    try:
        cur = conn.cursor()
        for segment in ("retail", "commercial"):
            path = STAGING_DIR / f"{segment}_payments_clean.parquet"
            if not path.exists():
                log.warning("Clean file not found: %s – skipping", path)
                continue

            df = pd.read_parquet(path)
            for col in PP_COLS:
                if col not in df.columns:
                    df[col] = None

            chunk_size = 5000
            for start in range(0, len(df), chunk_size):
                chunk = df.iloc[start : start + chunk_size]
                rows  = [tuple(r) for r in chunk[PP_COLS].itertuples(index=False, name=None)]
                execute_values(cur, UPSERT_PP_SQL, rows, page_size=chunk_size)
                total_inserted += len(rows)

        conn.commit()
        log.info("[LOAD-PG] Total payment rows upserted: %d", total_inserted)
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ── DQ Results ────────────────────────────────────────────────────────────────

def write_dq_results(**ctx) -> None:
    ti = ctx["ti"]
    conn = _get_conn()
    today = date.today()
    try:
        cur = conn.cursor()
        for segment in ("retail", "commercial"):
            task_id = f"validate_{segment}"
            results = ti.xcom_pull(task_ids=task_id, key="dq_results") or []
            for r in results:
                cur.execute(
                    """
                    INSERT INTO dq_checks
                        (run_date, check_name, segment, affected_count, total_count, severity, description, sample_ids)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT DO NOTHING
                    """,
                    (
                        today,
                        r["check_name"],
                        r["segment"],
                        r["affected_count"],
                        r["total_count"],
                        r["severity"],
                        r["description"],
                        r.get("sample_ids", []),
                    ),
                )
        conn.commit()
        log.info("[LOAD-PG] DQ results written for %s", today)
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ── Developer notes ───────────────────────────────────────────────────────────
#
# Why psycopg2 execute_values instead of SQLAlchemy?
#   execute_values sends a single multi-row INSERT with VALUES (...),(...),(...)
#   which is significantly faster than individual inserts or even SQLAlchemy
#   bulk_insert_mappings for large row counts. For 25K+ payment plan rows
#   per segment, this matters.
#
# Chunk size choice (2000 loans / 5000 payments):
#   PostgreSQL's max_stack_depth and parameter limit (~65535 $N parameters)
#   bound the practical chunk size. For LOAN_COLS (36 cols) × 2000 rows
#   = 72,000 parameters — safely under the limit. Payment plans have fewer
#   columns so we use a larger chunk.
#
# ON CONFLICT strategy:
#   Loans use DO UPDATE to capture status changes (e.g. days_past_due goes
#   from 0 → 30). Payment plans use DO UPDATE only for the columns that can
#   change after creation (actual_payment_date, installment_status,
#   remaining_* balances). Immutable columns (principal, scheduled_date)
#   are not updated to avoid overwriting corrections.
