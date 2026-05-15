"""
Transform task: clean, cast, and enrich staged loan & payment data.
Outputs clean parquet files ready for loading into PostgreSQL.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

import numpy as np
import pandas as pd

log = logging.getLogger(__name__)

STAGING_DIR = Path(os.environ.get("STAGING_DIR", "/data/staging"))


# ── Helpers ───────────────────────────────────────────────────────────────────

def _parse_yyyymmdd(series: pd.Series) -> pd.Series:
    """Convert integer YYYYMMDD columns to proper dates."""
    return pd.to_datetime(
        series.astype(str).str.replace(r"\.0$", "", regex=True),
        format="%Y%m%d",
        errors="coerce",
    ).dt.date


def _dpd_bucket(days: pd.Series) -> pd.Series:
    bins   = [-1, 0, 30, 60, 90, 120, 180, 999_999]
    labels = ["Current", "1-30 DPD", "31-60 DPD", "61-90 DPD",
              "91-120 DPD", "121-180 DPD", "180+ DPD"]
    return pd.cut(days, bins=bins, labels=labels).astype(str)


# ── Loan transforms ───────────────────────────────────────────────────────────

def _transform_retail(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out["loan_segment"] = "retail"

    # Date columns
    for col in ["loan_start_date", "final_maturity_date", "first_payment_date", "loan_closing_date"]:
        out[col] = _parse_yyyymmdd(out[col])

    # Numeric safety
    for col in ["days_past_due", "total_installment_count",
                "outstanding_installment_count", "paid_installment_count",
                "original_loan_amount", "outstanding_principal_balance",
                "grace_period_months", "installment_frequency"]:
        out[col] = pd.to_numeric(out[col], errors="coerce").fillna(0).astype(int)

    for col in ["nominal_interest_rate", "total_interest_amount",
                "kkdf_rate", "kkdf_amount", "bsmv_rate", "bsmv_amount",
                "internal_rating", "external_rating"]:
        out[col] = pd.to_numeric(out[col], errors="coerce")

    # Derived
    out["dpd_bucket"] = _dpd_bucket(out["days_past_due"])
    out["installment_diff"] = (
        out["total_installment_count"]
        - out["paid_installment_count"]
        - out["outstanding_installment_count"]
    )

    # Rename to unified schema
    out.rename(columns={
        "customer_district_code": "customer_district_code",
        "customer_province_code": "customer_province_code",
    }, inplace=True)

    # Fill commercial-only cols with None
    for col in ["loan_product_type", "loan_status_flag", "customer_region_code",
                "sector_code", "internal_credit_rating", "default_probability",
                "risk_class", "customer_segment"]:
        if col not in out.columns:
            out[col] = None

    return out


def _transform_commercial(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out["loan_segment"] = "commercial"

    for col in ["loan_start_date", "final_maturity_date", "first_payment_date", "loan_closing_date"]:
        out[col] = _parse_yyyymmdd(out[col])

    int_cols = ["days_past_due", "total_installment_count", "outstanding_installment_count",
                "paid_installment_count", "original_loan_amount", "outstanding_principal_balance",
                "grace_period_months", "installment_frequency", "loan_product_type",
                "sector_code", "risk_class", "customer_segment", "internal_credit_rating"]
    for col in int_cols:
        if col in out.columns:
            out[col] = pd.to_numeric(out[col], errors="coerce").fillna(0).astype(int)

    float_cols = ["nominal_interest_rate", "total_interest_amount", "kkdf_rate", "kkdf_amount",
                  "bsmv_rate", "bsmv_amount", "default_probability", "internal_rating", "external_rating"]
    for col in float_cols:
        if col in out.columns:
            out[col] = pd.to_numeric(out[col], errors="coerce")

    out["dpd_bucket"] = _dpd_bucket(out["days_past_due"])
    out["installment_diff"] = (
        out["total_installment_count"]
        - out["paid_installment_count"]
        - out["outstanding_installment_count"]
    )

    for col in ["insurance_included", "customer_district_code", "customer_province_code"]:
        if col not in out.columns:
            out[col] = None

    return out


# ── Payment transforms ────────────────────────────────────────────────────────

def _transform_payment_df(df: pd.DataFrame, segment: str) -> pd.DataFrame:
    out = df.copy()
    out["loan_segment"] = segment

    # scheduled_payment_date may be ISO string already
    out["scheduled_payment_date"] = pd.to_datetime(
        out["scheduled_payment_date"], errors="coerce"
    ).dt.date

    # actual_payment_date is YYYYMMDD int (or blank when not paid)
    out["actual_payment_date"] = out["actual_payment_date"].apply(
        lambda x: _parse_yyyymmdd(pd.Series([x]))[0]
        if pd.notna(x) and str(x).strip() not in ("", "nan", "0")
        else None
    )

    int_cols = ["installment_number", "installment_amount", "principal_component",
                "remaining_principal"]
    for col in int_cols:
        out[col] = pd.to_numeric(out[col], errors="coerce").fillna(0).astype(int)

    float_cols = ["interest_component", "kkdf_component", "bsmv_component",
                  "remaining_interest", "remaining_kkdf", "remaining_bsmv"]
    for col in float_cols:
        out[col] = pd.to_numeric(out[col], errors="coerce").fillna(0.0)

    # payment_month for aggregation
    out["payment_month"] = pd.to_datetime(out["scheduled_payment_date"]).dt.to_period("M").astype(str)

    # days_late (only for paid installments)
    paid_mask = out["installment_status"] == "K"
    out.loc[paid_mask, "days_late"] = (
        pd.to_datetime(out.loc[paid_mask, "actual_payment_date"])
        - pd.to_datetime(out.loc[paid_mask, "scheduled_payment_date"])
    ).dt.days
    out["days_late"] = out["days_late"].where(paid_mask, other=np.nan)

    return out


# ── Public entrypoints ────────────────────────────────────────────────────────

def transform_loans(segment: str, **ctx) -> None:
    dataset  = f"{segment}_credit"
    in_path  = STAGING_DIR / f"{dataset}_raw.parquet"
    out_path = STAGING_DIR / f"{dataset}_clean.parquet"

    df = pd.read_parquet(in_path)
    log.info("[TRANSFORM/%s] Input: %d rows", segment, len(df))

    df_clean = _transform_retail(df) if segment == "retail" else _transform_commercial(df)

    # Drop fully duplicate rows
    before = len(df_clean)
    df_clean.drop_duplicates(subset=["loan_account_number"], keep="first", inplace=True)
    log.info("[TRANSFORM/%s] Dropped %d duplicates", segment, before - len(df_clean))

    df_clean.to_parquet(out_path, index=False)
    ctx["ti"].xcom_push(key="clean_path", value=str(out_path))
    log.info("[TRANSFORM/%s] Output: %d rows → %s", segment, len(df_clean), out_path)


def transform_payments(segment: str, **ctx) -> None:
    dataset  = f"{segment}_payments"
    in_path  = STAGING_DIR / f"{dataset}_raw.parquet"
    out_path = STAGING_DIR / f"{dataset}_clean.parquet"

    df = pd.read_parquet(in_path)
    log.info("[TRANSFORM-PAYMENTS/%s] Input: %d rows", segment, len(df))

    df_clean = _transform_payment_df(df, segment)
    df_clean.to_parquet(out_path, index=False)

    ctx["ti"].xcom_push(key="clean_path", value=str(out_path))
    log.info("[TRANSFORM-PAYMENTS/%s] Output: %d rows → %s", segment, len(df_clean), out_path)


# ── Developer notes ───────────────────────────────────────────────────────────
#
# Why parquet for inter-task staging?
#   Parquet preserves dtypes (date, Decimal) so downstream tasks don't have to
#   re-infer types from CSV strings. It is ~10x smaller than CSV for numeric
#   data and reads ~5x faster with PyArrow.
#
# Why two separate transform functions?
#   Retail and commercial loans share ~60% of columns but have different
#   extras (insurance_included vs sector_code, risk_class, etc.). A single
#   function with if-else branching would obscure the logic; two functions
#   are cleaner and independently testable.
#
# installment_diff column:
#   Computed here so the load step can write it straight to dq_checks without
#   re-scanning the data. A nonzero diff is the root cause of the
#   "installment_count_mismatch" DQ check (see validate.py).
#
# days_late (payment plans):
#   Only meaningful for paid installments (status == 'K'). Left as NaN for
#   future / unpaid rows so aggregate queries (avg days late) ignore them.
