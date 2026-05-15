-- ============================================================
-- ClickHouse Data Warehouse Schema
-- Optimised for analytical queries (OLAP)
-- ============================================================

-- ─────────────────────────────────────────────────────────────
-- FACT: LOAN PORTFOLIO DAILY SNAPSHOTS
-- MergeTree engine: best for time-series portfolio data
-- ─────────────────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS fact_loan_portfolio
(
    snapshot_date               Date,
    loan_account_number         String,
    customer_id                 String,
    loan_segment                LowCardinality(String),   -- 'retail' | 'commercial'
    customer_type               LowCardinality(String),
    loan_status_code            LowCardinality(String),

    -- Geography
    customer_province_code      LowCardinality(String),
    customer_region_code        LowCardinality(String),
    sector_code                 Nullable(Int32),

    -- Amounts
    original_loan_amount        Int64,
    outstanding_principal_balance Int64,
    total_interest_amount       Decimal(18, 2),

    -- Rates
    nominal_interest_rate       Decimal(8, 4),
    kkdf_rate                   Decimal(8, 4),
    bsmv_rate                   Decimal(8, 4),

    -- Installments
    total_installment_count     Int32,
    paid_installment_count      Int32,
    outstanding_installment_count Int32,
    days_past_due               Int32,

    -- DPD bucket (pre-computed for fast filtering)
    dpd_bucket                  LowCardinality(String),

    -- Risk
    risk_class                  Nullable(Int32),
    internal_rating             Nullable(Decimal(8, 2)),
    default_probability         Nullable(Decimal(6, 4)),

    -- Retail extras
    insurance_included          LowCardinality(String),

    -- Dates
    loan_start_date             Date,
    final_maturity_date         Date,

    -- Partition/sort keys
    loaded_at                   DateTime DEFAULT now()
)
ENGINE = MergeTree()
PARTITION BY toYYYYMM(snapshot_date)
ORDER BY (loan_segment, snapshot_date, loan_account_number)
SETTINGS index_granularity = 8192;

-- ─────────────────────────────────────────────────────────────
-- FACT: PAYMENT PLAN
-- ─────────────────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS fact_payment_plan
(
    loan_account_number         String,
    loan_segment                LowCardinality(String),
    installment_number          Int32,
    scheduled_payment_date      Date,
    actual_payment_date         Nullable(Date),
    installment_amount          Int64,
    principal_component         Int64,
    interest_component          Decimal(16, 2),
    kkdf_component              Decimal(16, 2),
    bsmv_component              Decimal(16, 2),
    installment_status          LowCardinality(String),   -- A | K
    remaining_principal         Int64,

    -- Pre-computed
    days_late                   Nullable(Int32),          -- actual - scheduled (if paid late)
    payment_month               Date,                     -- DATE_TRUNC('month', scheduled)
    loaded_at                   DateTime DEFAULT now()
)
ENGINE = MergeTree()
PARTITION BY toYYYYMM(scheduled_payment_date)
ORDER BY (loan_segment, loan_account_number, installment_number)
SETTINGS index_granularity = 8192;

-- ─────────────────────────────────────────────────────────────
-- AGGREGATE: PORTFOLIO KPIs BY DAY + SEGMENT
-- (Refreshed daily by Airflow)
-- ─────────────────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS agg_portfolio_daily
(
    snapshot_date               Date,
    loan_segment                LowCardinality(String),
    total_loans                 Int64,
    total_origination           Int64,
    total_outstanding           Int64,
    delinquent_loans            Int64,
    npl_loans                   Int64,
    delinquency_rate            Float64,
    npl_rate                    Float64,
    avg_interest_rate           Float64,
    total_kkdf                  Decimal(18, 2),
    total_bsmv                  Decimal(18, 2)
)
ENGINE = ReplacingMergeTree()
ORDER BY (snapshot_date, loan_segment);

-- ─────────────────────────────────────────────────────────────
-- AGGREGATE: COLLECTION RATIO BY MONTH
-- ─────────────────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS agg_collection_monthly
(
    payment_month               Date,
    loan_segment                LowCardinality(String),
    total_installments          Int64,
    paid_installments           Int64,
    total_amount_due            Int64,
    amount_collected            Int64,
    collection_rate_pct         Float64
)
ENGINE = ReplacingMergeTree()
ORDER BY (payment_month, loan_segment);

-- ─────────────────────────────────────────────────────────────
-- AGGREGATE: DPD AGING MATRIX
-- ─────────────────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS agg_dpd_aging
(
    snapshot_date               Date,
    loan_segment                LowCardinality(String),
    dpd_bucket                  LowCardinality(String),
    loan_count                  Int64,
    outstanding_balance         Int64
)
ENGINE = ReplacingMergeTree()
ORDER BY (snapshot_date, loan_segment, dpd_bucket);

-- ─────────────────────────────────────────────────────────────
-- ANALYTICAL VIEWS (Materialised for dashboard speed)
-- ─────────────────────────────────────────────────────────────

-- Portfolio summary (used by /api/portfolio/summary)
CREATE VIEW v_portfolio_summary AS
SELECT
    loan_segment,
    COUNT(*)                                           AS total_loans,
    SUM(original_loan_amount)                          AS total_origination,
    SUM(outstanding_principal_balance)                 AS total_outstanding,
    countIf(days_past_due > 0)                        AS delinquent_loans,
    countIf(days_past_due > 90)                       AS npl_loans,
    round(countIf(days_past_due > 0) / COUNT(*) * 100, 2) AS delinquency_rate_pct,
    round(avg(toFloat64(nominal_interest_rate)), 2)    AS avg_interest_rate
FROM fact_loan_portfolio
WHERE snapshot_date = (SELECT max(snapshot_date) FROM fact_loan_portfolio)
GROUP BY loan_segment;

-- Geographic concentration (retail by province)
CREATE VIEW v_geographic_concentration AS
SELECT
    customer_province_code,
    COUNT(*)                         AS loan_count,
    SUM(original_loan_amount)        AS total_volume,
    SUM(outstanding_principal_balance) AS outstanding_balance,
    round(SUM(original_loan_amount) * 100.0
        / SUM(SUM(original_loan_amount)) OVER (), 2) AS volume_share_pct
FROM fact_loan_portfolio
WHERE loan_segment = 'retail'
  AND snapshot_date = (SELECT max(snapshot_date) FROM fact_loan_portfolio)
GROUP BY customer_province_code
ORDER BY total_volume DESC;

-- Sector risk (commercial)
CREATE VIEW v_sector_risk AS
SELECT
    sector_code,
    COUNT(*)                                      AS loan_count,
    SUM(outstanding_principal_balance)            AS outstanding_balance,
    countIf(days_past_due > 0)                   AS delinquent_count,
    round(countIf(days_past_due > 0) / COUNT(*) * 100, 2) AS delinquency_rate_pct,
    round(avg(toFloat64(default_probability)) * 100, 4)    AS avg_pd_pct
FROM fact_loan_portfolio
WHERE loan_segment = 'commercial'
  AND snapshot_date = (SELECT max(snapshot_date) FROM fact_loan_portfolio)
GROUP BY sector_code
ORDER BY outstanding_balance DESC;
