"""
Validate task: runs data-quality checks on staged parquet files.
Results are pushed to XCom and later written to the dq_checks table.
Critical failures halt the pipeline via BranchPythonOperator.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import pandas as pd

log = logging.getLogger(__name__)

STAGING_DIR = Path(os.environ.get("STAGING_DIR", "/data/staging"))
Severity = Literal["high", "medium", "low", "info"]


@dataclass
class DQResult:
    check_name: str
    segment: str
    affected_count: int
    total_count: int
    severity: Severity
    description: str
    sample_ids: list[str] = field(default_factory=list)

    @property
    def pct_affected(self) -> float:
        return round(self.affected_count / max(self.total_count, 1) * 100, 2)

    @property
    def is_critical(self) -> bool:
        return self.severity == "high" and self.affected_count > 0


def _check_installment_consistency(df: pd.DataFrame, segment: str) -> DQResult:
    diff = df["total_installment_count"] - (
        df["paid_installment_count"] + df["outstanding_installment_count"]
    )
    bad = df[diff != 0]
    return DQResult(
        check_name="installment_count_mismatch",
        segment=segment,
        affected_count=len(bad),
        total_count=len(df),
        severity="high",
        description=(
            "total_installment_count ≠ paid + outstanding. "
            "Likely caused by grace-period installments or loan restructuring."
        ),
        sample_ids=bad["loan_account_number"].head(10).tolist(),
    )


def _check_zero_interest_with_balance(df: pd.DataFrame, segment: str) -> DQResult:
    mask = (df["nominal_interest_rate"] == 0) & (df["outstanding_principal_balance"] > 0)
    bad  = df[mask]
    return DQResult(
        check_name="zero_interest_with_positive_balance",
        segment=segment,
        affected_count=len(bad),
        total_count=len(df),
        severity="medium",
        description=(
            "Loans with 0% interest rate but positive outstanding balance. "
            "Expected for revolving/overdraft products (loan_product_type=4) "
            "but should be excluded from interest income calculations."
        ),
        sample_ids=bad["loan_account_number"].head(10).tolist(),
    )


def _check_negative_amounts(df: pd.DataFrame, segment: str) -> list[DQResult]:
    results = []
    for col in ["original_loan_amount", "outstanding_principal_balance"]:
        bad = df[df[col] < 0]
        results.append(DQResult(
            check_name=f"negative_{col}",
            segment=segment,
            affected_count=len(bad),
            total_count=len(df),
            severity="high",
            description=f"Negative values found in {col}. Possible sign-flip during export.",
            sample_ids=bad["loan_account_number"].head(10).tolist(),
        ))
    return results


def _check_date_ordering(df: pd.DataFrame, segment: str) -> DQResult:
    start  = pd.to_datetime(df["loan_start_date"].astype(str),   format="%Y%m%d", errors="coerce")
    mature = pd.to_datetime(df["final_maturity_date"].astype(str), format="%Y%m%d", errors="coerce")
    bad    = df[start > mature]
    return DQResult(
        check_name="start_date_after_maturity",
        segment=segment,
        affected_count=len(bad),
        total_count=len(df),
        severity="high",
        description="loan_start_date > final_maturity_date — logically impossible.",
        sample_ids=bad["loan_account_number"].head(10).tolist(),
    )


def _check_missing_ratings(df: pd.DataFrame, segment: str) -> list[DQResult]:
    results = []
    for col in ["internal_rating", "external_rating"]:
        if col not in df.columns:
            continue
        n_missing = df[col].isna().sum()
        results.append(DQResult(
            check_name=f"missing_{col}",
            segment=segment,
            affected_count=int(n_missing),
            total_count=len(df),
            severity="low",
            description=f"NULL values in {col}. These customers lack a rating record.",
        ))
    return results


def _check_duplicate_loan_numbers(df: pd.DataFrame, segment: str) -> DQResult:
    dupes = df["loan_account_number"].duplicated()
    bad   = df[dupes]
    return DQResult(
        check_name="duplicate_loan_account_number",
        segment=segment,
        affected_count=int(dupes.sum()),
        total_count=len(df),
        severity="high",
        description="Duplicate loan_account_number values — primary key violation.",
        sample_ids=bad["loan_account_number"].head(10).tolist(),
    )


def _check_dpd_vs_status(df: pd.DataFrame, segment: str) -> DQResult:
    """DPD > 0 but status_code = 'K' (closed) is contradictory."""
    if "loan_status_code" not in df.columns:
        return DQResult("dpd_status_mismatch", segment, 0, len(df), "info", "N/A")
    mask = (df["days_past_due"] > 0) & (df["loan_status_code"] == "K")
    bad  = df[mask]
    return DQResult(
        check_name="dpd_on_closed_loan",
        segment=segment,
        affected_count=len(bad),
        total_count=len(df),
        severity="medium",
        description="days_past_due > 0 on a closed loan — status and DPD are inconsistent.",
        sample_ids=bad["loan_account_number"].head(10).tolist(),
    )


def run_dq_checks(segment: str, **ctx) -> None:
    """
    Run all DQ checks for a given segment.
    Pushes results list and critical_count to XCom.
    """
    dataset = f"{segment}_credit"
    path    = STAGING_DIR / f"{dataset}_raw.parquet"

    if not path.exists():
        raise FileNotFoundError(f"Staging file not found: {path}")

    df = pd.read_parquet(path)
    log.info("[DQ/%s] Running checks on %d rows", segment, len(df))

    results: list[DQResult] = []
    results.append(_check_duplicate_loan_numbers(df, segment))
    results.append(_check_installment_consistency(df, segment))
    results.append(_check_date_ordering(df, segment))
    results.append(_check_dpd_vs_status(df, segment))
    results.extend(_check_negative_amounts(df, segment))
    results.extend(_check_missing_ratings(df, segment))

    if segment == "commercial":
        results.append(_check_zero_interest_with_balance(df, segment))

    critical_count = sum(1 for r in results if r.is_critical and r.affected_count > 0)

    # Serialise for XCom
    serialised = [
        {
            "check_name":     r.check_name,
            "segment":        r.segment,
            "affected_count": r.affected_count,
            "total_count":    r.total_count,
            "pct_affected":   r.pct_affected,
            "severity":       r.severity,
            "description":    r.description,
            "sample_ids":     r.sample_ids,
        }
        for r in results
    ]

    ti = ctx["ti"]
    ti.xcom_push(key="dq_results",     value=serialised)
    ti.xcom_push(key="critical_count", value=critical_count)

    for r in results:
        level = log.warning if r.severity in ("high", "medium") else log.info
        level("[DQ/%s] %-40s  affected=%d/%d (%.1f%%)",
              segment, r.check_name, r.affected_count, r.total_count, r.pct_affected)

    log.info("[DQ/%s] Done — %d checks, %d critical", segment, len(results), critical_count)


# ── Developer notes ───────────────────────────────────────────────────────────
#
# Severity classification:
#   high   → pipeline halts (branch_dq in DAG routes to notify_dq_failure)
#   medium → logged and written to dq_checks; pipeline continues
#   low    → informational; written to dq_checks for audit trail
#   info   → expected null patterns (e.g. loan_closing_date NULL on active loans)
#
# Adding a new DQ check:
#   1. Write a function _check_<name>(df, segment) → DQResult
#   2. Call it inside run_dq_checks() and append to `results`
#   3. The check is automatically written to dq_checks table by load_postgres.py
#      and visible in the Admin → DQ Report page of the frontend.
#
# Why push results through XCom?
#   Airflow XCom is the recommended way to pass small payloads (< 1 MB)
#   between tasks. The full DQ result list is serialised to JSON, which is
#   well within the XCom size limit for typical check volumes.
#   For larger sample_ids lists, truncate to 10 items (as done above).
