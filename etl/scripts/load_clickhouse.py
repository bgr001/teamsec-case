"""
load_clickhouse.py – syncs aggregated data from PostgreSQL to ClickHouse.
write_snapshot.py  – writes a daily portfolio snapshot row.
"""

from __future__ import annotations

import logging
import os
from datetime import date

import pandas as pd
import psycopg2
from clickhouse_driver import Client as ChClient

log = logging.getLogger(__name__)

PG_DSN  = os.environ["POSTGRES_DSN"]
CH_HOST = os.environ.get("CLICKHOUSE_HOST", "clickhouse")
CH_PORT = int(os.environ.get("CLICKHOUSE_PORT", "9000"))
CH_DB   = os.environ.get("CLICKHOUSE_DB", "loan_dw")
CH_USER = os.environ.get("CLICKHOUSE_USER", "default")
CH_PASS = os.environ.get("CLICKHOUSE_PASSWORD", "")


def _pg_conn():
    return psycopg2.connect(PG_DSN)


def _ch_client():
    return ChClient(
        host=CH_HOST, port=CH_PORT, database=CH_DB,
        user=CH_USER, password=CH_PASS,
    )


# ── ClickHouse sync ───────────────────────────────────────────────────────────

def sync_to_clickhouse(**ctx) -> None:
    """
    Pull today's clean data from PostgreSQL and insert into ClickHouse fact tables.
    Uses INSERT … SELECT via pandas as the bridge (acceptable for daily batch volumes).
    """
    today = date.today().isoformat()
    ch    = _ch_client()
    pg    = _pg_conn()

    # ── fact_loan_portfolio ──────────────────────────────────────
    log.info("[CH] Loading fact_loan_portfolio for %s", today)
    df_loans = pd.read_sql(
        f"""
        SELECT
            '{today}'::date              AS snapshot_date,
            loan_account_number, customer_id, customer_type, loan_segment,
            loan_status_code,
            COALESCE(customer_province_code, '')   AS customer_province_code,
            COALESCE(customer_region_code,  '')    AS customer_region_code,
            sector_code,
            original_loan_amount, outstanding_principal_balance,
            total_interest_amount,
            nominal_interest_rate, kkdf_rate, bsmv_rate,
            total_installment_count, paid_installment_count, outstanding_installment_count,
            days_past_due,
            CASE
                WHEN days_past_due = 0   THEN 'Current'
                WHEN days_past_due <= 30  THEN '1-30 DPD'
                WHEN days_past_due <= 60  THEN '31-60 DPD'
                WHEN days_past_due <= 90  THEN '61-90 DPD'
                WHEN days_past_due <= 120 THEN '91-120 DPD'
                WHEN days_past_due <= 180 THEN '121-180 DPD'
                ELSE '180+ DPD'
            END                          AS dpd_bucket,
            risk_class, internal_rating, default_probability,
            COALESCE(insurance_included, '') AS insurance_included,
            loan_start_date, final_maturity_date
        FROM loans
        """,
        pg,
    )
    ch.execute("INSERT INTO fact_loan_portfolio VALUES", df_loans.to_dict("records"))
    log.info("[CH] Inserted %d rows into fact_loan_portfolio", len(df_loans))

    # ── fact_payment_plan ────────────────────────────────────────
    log.info("[CH] Loading fact_payment_plan")
    df_pp = pd.read_sql(
        """
        SELECT
            loan_account_number, loan_segment, installment_number,
            scheduled_payment_date, actual_payment_date,
            installment_amount, principal_component,
            interest_component, kkdf_component, bsmv_component,
            installment_status, remaining_principal,
            CASE WHEN installment_status = 'K' THEN
                actual_payment_date - scheduled_payment_date
            END                    AS days_late,
            DATE_TRUNC('month', scheduled_payment_date)::date AS payment_month
        FROM payment_plans
        """,
        pg,
    )
    ch.execute("INSERT INTO fact_payment_plan VALUES", df_pp.to_dict("records"))
    log.info("[CH] Inserted %d rows into fact_payment_plan", len(df_pp))

    # ── agg_dpd_aging ────────────────────────────────────────────
    ch.execute(f"""
        INSERT INTO agg_dpd_aging
        SELECT
            today()                      AS snapshot_date,
            loan_segment,
            dpd_bucket,
            count()                      AS loan_count,
            sum(outstanding_principal_balance) AS outstanding_balance
        FROM fact_loan_portfolio
        WHERE snapshot_date = today()
        GROUP BY loan_segment, dpd_bucket
    """)

    # ── agg_collection_monthly ───────────────────────────────────
    ch.execute(f"""
        INSERT INTO agg_collection_monthly
        SELECT
            payment_month,
            loan_segment,
            count()                                                  AS total_installments,
            countIf(installment_status = 'K')                       AS paid_installments,
            sum(installment_amount)                                  AS total_amount_due,
            sumIf(installment_amount, installment_status = 'K')     AS amount_collected,
            round(
                sumIf(installment_amount, installment_status = 'K') * 100.0
                / nullIf(sum(installment_amount), 0), 2
            )                                                        AS collection_rate_pct
        FROM fact_payment_plan
        GROUP BY payment_month, loan_segment
    """)

    pg.close()
    log.info("[CH] Sync complete")


# ── Daily snapshot ────────────────────────────────────────────────────────────

def create_snapshot(**ctx) -> None:
    """Write a row to portfolio_snapshots in PostgreSQL for trend tracking."""
    pg  = _pg_conn()
    cur = pg.cursor()
    today = date.today()

    cur.execute("""
        INSERT INTO portfolio_snapshots
            (snapshot_date, loan_segment, total_loans, total_origination,
             total_outstanding, delinquent_loans, delinquency_rate,
             npl_loans, avg_interest_rate)
        SELECT
            %s,
            loan_segment,
            COUNT(*)                                           AS total_loans,
            SUM(original_loan_amount)                          AS total_origination,
            SUM(outstanding_principal_balance)                 AS total_outstanding,
            COUNT(*) FILTER (WHERE days_past_due > 0)          AS delinquent_loans,
            ROUND(
                COUNT(*) FILTER (WHERE days_past_due > 0)::numeric / COUNT(*), 4
            )                                                  AS delinquency_rate,
            COUNT(*) FILTER (WHERE days_past_due > 90)         AS npl_loans,
            AVG(nominal_interest_rate)                         AS avg_interest_rate
        FROM loans
        GROUP BY loan_segment
        ON CONFLICT (snapshot_date, loan_segment) DO UPDATE SET
            total_loans        = EXCLUDED.total_loans,
            total_outstanding  = EXCLUDED.total_outstanding,
            delinquent_loans   = EXCLUDED.delinquent_loans,
            delinquency_rate   = EXCLUDED.delinquency_rate,
            npl_loans          = EXCLUDED.npl_loans,
            avg_interest_rate  = EXCLUDED.avg_interest_rate
    """, (today,))

    pg.commit()
    pg.close()
    log.info("[SNAPSHOT] Written portfolio snapshot for %s", today)
