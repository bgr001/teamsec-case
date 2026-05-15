"""
Extract task: reads source CSV files, validates file integrity,
and stages raw data to a parquet staging area.
"""

from __future__ import annotations

import hashlib
import logging
import os
from pathlib import Path

import pandas as pd

log = logging.getLogger(__name__)

STAGING_DIR = Path(os.environ.get("STAGING_DIR", "/data/staging"))
STAGING_DIR.mkdir(parents=True, exist_ok=True)

EXPECTED_SCHEMAS: dict[str, list[str]] = {
    "retail_credit": [
        "customer_id", "customer_type", "loan_account_number", "loan_status_code",
        "days_past_due", "final_maturity_date", "total_installment_count",
        "outstanding_installment_count", "paid_installment_count", "first_payment_date",
        "original_loan_amount", "outstanding_principal_balance", "nominal_interest_rate",
        "total_interest_amount", "kkdf_rate", "kkdf_amount", "bsmv_rate", "bsmv_amount",
        "grace_period_months", "installment_frequency", "loan_start_date", "loan_closing_date",
        "insurance_included", "customer_district_code", "customer_province_code",
        "internal_rating", "external_rating",
    ],
    "commercial_credit": [
        "loan_account_number", "customer_type", "customer_id", "loan_product_type",
        "loan_status_code", "loan_status_flag", "days_past_due", "final_maturity_date",
        "total_installment_count", "outstanding_installment_count", "paid_installment_count",
        "first_payment_date", "original_loan_amount", "outstanding_principal_balance",
        "nominal_interest_rate", "total_interest_amount", "kkdf_rate", "kkdf_amount",
        "bsmv_rate", "bsmv_amount", "grace_period_months", "installment_frequency",
        "loan_start_date", "loan_closing_date", "customer_region_code", "sector_code",
        "internal_credit_rating", "default_probability", "risk_class", "customer_segment",
        "internal_rating", "external_rating",
    ],
    "retail_payments": [
        "loan_account_number", "installment_number", "actual_payment_date",
        "scheduled_payment_date", "installment_amount", "principal_component",
        "interest_component", "kkdf_component", "bsmv_component", "installment_status",
        "remaining_principal", "remaining_interest", "remaining_kkdf", "remaining_bsmv",
    ],
    "commercial_payments": [
        "loan_account_number", "installment_number", "actual_payment_date",
        "scheduled_payment_date", "installment_amount", "principal_component",
        "interest_component", "kkdf_component", "bsmv_component", "installment_status",
        "remaining_principal", "remaining_interest", "remaining_kkdf", "remaining_bsmv",
    ],
}


def _file_checksum(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def extract_csv(source_path: str, dataset: str, **ctx) -> None:
    """
    Read a semicolon-delimited CSV, validate schema, push to XCom as parquet path.

    Args:
        source_path: Absolute path to the source CSV file.
        dataset:     One of 'retail_credit', 'commercial_credit',
                     'retail_payments', 'commercial_payments'.
    """
    path = Path(source_path)
    if not path.exists():
        raise FileNotFoundError(f"Source file not found: {source_path}")

    checksum = _file_checksum(source_path)
    log.info("Extracting %s | checksum=%s", dataset, checksum)

    df = pd.read_csv(source_path, sep=";", low_memory=False)

    # Schema validation
    expected = set(EXPECTED_SCHEMAS[dataset])
    actual    = set(df.columns)
    missing   = expected - actual
    extra     = actual - expected
    if missing:
        raise ValueError(f"[{dataset}] Missing columns: {missing}")
    if extra:
        log.warning("[%s] Unexpected extra columns (will keep): %s", dataset, extra)

    log.info("[%s] Loaded %d rows × %d cols", dataset, len(df), len(df.columns))

    # Stage as parquet (faster downstream reads)
    out_path = STAGING_DIR / f"{dataset}_raw.parquet"
    df.to_parquet(out_path, index=False)

    # Push metadata to XCom
    ti = ctx["ti"]
    ti.xcom_push(key="staging_path",  value=str(out_path))
    ti.xcom_push(key="row_count",     value=len(df))
    ti.xcom_push(key="checksum",      value=checksum)

    log.info("[%s] Staged to %s", dataset, out_path)
