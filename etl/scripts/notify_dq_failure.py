"""
notify_dq_failure.py
Sends an alert (log + email stub) when critical DQ issues halt the pipeline.
"""

from __future__ import annotations

import logging
import os
import smtplib
from email.mime.text import MIMEText

log = logging.getLogger(__name__)

ALERT_EMAIL = os.environ.get("ALERT_EMAIL", "data-alerts@bank.internal")
SMTP_HOST   = os.environ.get("SMTP_HOST", "localhost")


def send_alert(**ctx) -> None:
    ti = ctx["ti"]

    issues = []
    for segment in ("retail", "commercial"):
        results = ti.xcom_pull(task_ids=f"validate_{segment}", key="dq_results") or []
        critical = [r for r in results if r["severity"] == "high" and r["affected_count"] > 0]
        issues.extend(critical)

    if not issues:
        log.info("[DQ-ALERT] No critical issues to report")
        return

    body_lines = [
        "Critical data quality issues were detected and the ETL pipeline has been halted.",
        "",
        f"Run date : {ctx['ds']}",
        f"Issues   : {len(issues)} critical checks failed",
        "",
    ]
    for issue in issues:
        body_lines.append(
            f"  [{issue['segment'].upper()}] {issue['check_name']}: "
            f"{issue['affected_count']:,} / {issue['total_count']:,} rows affected "
            f"({issue['pct_affected']:.1f}%)"
        )
        body_lines.append(f"    → {issue['description']}")

    body_lines += [
        "",
        "Action required: investigate the issues above, resolve them, and re-trigger the DAG.",
        "Airflow UI: http://airflow:8080/dags/loan_portfolio_etl",
    ]
    body = "\n".join(body_lines)

    log.warning("[DQ-ALERT]\n%s", body)

    # Email (no-op if SMTP not configured)
    try:
        msg = MIMEText(body)
        msg["Subject"] = f"[CRITICAL] Loan ETL DQ failure — {ctx['ds']}"
        msg["From"]    = "airflow@bank.internal"
        msg["To"]      = ALERT_EMAIL

        with smtplib.SMTP(SMTP_HOST, timeout=5) as s:
            s.sendmail(msg["From"], [ALERT_EMAIL], msg.as_string())
        log.info("[DQ-ALERT] Email sent to %s", ALERT_EMAIL)
    except Exception as exc:
        log.warning("[DQ-ALERT] Email not sent (%s) — alert logged above", exc)
