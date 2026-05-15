"""
write_snapshot.py
Writes a daily portfolio snapshot row to PostgreSQL for trend tracking.
Imported as a standalone module by the Airflow DAG.
"""

from __future__ import annotations

import logging
import os
from datetime import date

import psycopg2

log = logging.getLogger(__name__)

PG_DSN = os.environ["POSTGRES_DSN"]


def create_snapshot(**ctx) -> None:
    """Insert or replace today's portfolio KPI snapshot for both segments."""
    pg    = psycopg2.connect(PG_DSN)
    cur   = pg.cursor()
    today = date.today()

    try:
        cur.execute(
            """
            INSERT INTO portfolio_snapshots
                (snapshot_date, loan_segment, total_loans, total_origination,
                 total_outstanding, delinquent_loans, delinquency_rate,
                 npl_loans, avg_interest_rate)
            SELECT
                %s                                                            AS snapshot_date,
                loan_segment,
                COUNT(*)                                                      AS total_loans,
                SUM(original_loan_amount)                                     AS total_origination,
                SUM(outstanding_principal_balance)                            AS total_outstanding,
                COUNT(*) FILTER (WHERE days_past_due > 0)                    AS delinquent_loans,
                ROUND(
                    COUNT(*) FILTER (WHERE days_past_due > 0)::numeric
                    / NULLIF(COUNT(*), 0), 4
                )                                                             AS delinquency_rate,
                COUNT(*) FILTER (WHERE days_past_due > 90)                   AS npl_loans,
                ROUND(AVG(nominal_interest_rate)::numeric, 4)                AS avg_interest_rate
            FROM loans
            GROUP BY loan_segment
            ON CONFLICT (snapshot_date, loan_segment) DO UPDATE SET
                total_loans        = EXCLUDED.total_loans,
                total_origination  = EXCLUDED.total_origination,
                total_outstanding  = EXCLUDED.total_outstanding,
                delinquent_loans   = EXCLUDED.delinquent_loans,
                delinquency_rate   = EXCLUDED.delinquency_rate,
                npl_loans          = EXCLUDED.npl_loans,
                avg_interest_rate  = EXCLUDED.avg_interest_rate
            """,
            (today,),
        )
        pg.commit()
        log.info("[SNAPSHOT] Portfolio snapshot written for %s", today)
    except Exception:
        pg.rollback()
        raise
    finally:
        pg.close()
