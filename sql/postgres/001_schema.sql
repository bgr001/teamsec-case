-- ============================================================
-- PostgreSQL Operational Database Schema
-- Loan Portfolio Analytics Platform
-- ============================================================

-- Extensions
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS "pg_trgm";   -- for fast text search

-- ─────────────────────────────────────────────────────────────
-- ENUMS
-- ─────────────────────────────────────────────────────────────

CREATE TYPE user_role AS ENUM ('admin', 'normaluser', 'guest');
CREATE TYPE loan_segment AS ENUM ('retail', 'commercial');
CREATE TYPE installment_status AS ENUM ('A', 'K');  -- Active / Paid (Ödenmiş)
CREATE TYPE dq_severity AS ENUM ('high', 'medium', 'low', 'info');

-- ─────────────────────────────────────────────────────────────
-- USERS (multi-tenant)
-- ─────────────────────────────────────────────────────────────

CREATE TABLE users (
    id            UUID        PRIMARY KEY DEFAULT uuid_generate_v4(),
    username      VARCHAR(64) NOT NULL UNIQUE,
    password_hash VARCHAR(72) NOT NULL,          -- bcrypt output is always ≤72 chars
    role          user_role   NOT NULL DEFAULT 'guest',
    tenant_id     UUID        NOT NULL DEFAULT uuid_generate_v4(),
    created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_users_username   ON users(username);
CREATE INDEX idx_users_tenant_id  ON users(tenant_id);

-- Seed default users (passwords: Admin@1234, User@1234, guest123)
INSERT INTO users (username, password_hash, role) VALUES
    ('admin',    '$2b$12$placeholder_hash_admin',    'admin'),
    ('analyst',  '$2b$12$placeholder_hash_analyst',  'normaluser'),
    ('auditor',  '$2b$12$placeholder_hash_auditor',  'guest');

-- ─────────────────────────────────────────────────────────────
-- LOANS (unified retail + commercial)
-- ─────────────────────────────────────────────────────────────

CREATE TABLE loans (
    -- Identity
    id                            BIGSERIAL    PRIMARY KEY,
    loan_account_number           VARCHAR(32)  NOT NULL UNIQUE,
    customer_id                   VARCHAR(32)  NOT NULL,
    customer_type                 CHAR(1),                      -- I=Individual, V=Corporate, T=Tradesman
    loan_segment                  loan_segment NOT NULL,
    tenant_id                     UUID         NOT NULL DEFAULT uuid_generate_v4(),

    -- Loan status
    loan_status_code              CHAR(1)      NOT NULL,        -- A=Active
    loan_status_flag              CHAR(1),                      -- commercial only
    days_past_due                 INT          NOT NULL DEFAULT 0,
    loan_product_type             INT,                          -- commercial only

    -- Dates
    loan_start_date               DATE         NOT NULL,
    final_maturity_date           DATE         NOT NULL,
    first_payment_date            DATE,
    loan_closing_date             DATE,                         -- NULL for active loans

    -- Amounts (stored in Turkish Lira, integer for precision)
    original_loan_amount          BIGINT       NOT NULL,
    outstanding_principal_balance BIGINT       NOT NULL,

    -- Rates (NUMERIC for financial precision)
    nominal_interest_rate         NUMERIC(8,4) NOT NULL DEFAULT 0,
    total_interest_amount         NUMERIC(16,2),
    kkdf_rate                     NUMERIC(8,4) NOT NULL DEFAULT 0,
    kkdf_amount                   NUMERIC(16,2),
    bsmv_rate                     NUMERIC(8,4) NOT NULL DEFAULT 0,
    bsmv_amount                   NUMERIC(16,2),

    -- Installment structure
    total_installment_count       INT          NOT NULL DEFAULT 0,
    outstanding_installment_count INT          NOT NULL DEFAULT 0,
    paid_installment_count        INT          NOT NULL DEFAULT 0,
    grace_period_months           INT          NOT NULL DEFAULT 0,
    installment_frequency         INT          NOT NULL DEFAULT 1,

    -- Retail-specific
    insurance_included            CHAR(1),                      -- E=Yes, H=No
    customer_district_code        VARCHAR(32),
    customer_province_code        VARCHAR(32),

    -- Commercial-specific
    customer_region_code          VARCHAR(32),
    sector_code                   INT,
    internal_credit_rating        INT,
    default_probability           NUMERIC(6,4),
    risk_class                    INT,
    customer_segment              INT,

    -- Ratings (both segments)
    internal_rating               NUMERIC(8,2),
    external_rating               NUMERIC(8,2),

    -- Audit
    loaded_at                     TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at                    TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

-- Indexes for common query patterns
CREATE INDEX idx_loans_segment         ON loans(loan_segment);
CREATE INDEX idx_loans_customer_id     ON loans(customer_id);
CREATE INDEX idx_loans_dpd             ON loans(days_past_due);
CREATE INDEX idx_loans_status          ON loans(loan_status_code);
CREATE INDEX idx_loans_province        ON loans(customer_province_code);
CREATE INDEX idx_loans_region          ON loans(customer_region_code);
CREATE INDEX idx_loans_sector          ON loans(sector_code);
CREATE INDEX idx_loans_risk_class      ON loans(risk_class);
CREATE INDEX idx_loans_start_date      ON loans(loan_start_date);
CREATE INDEX idx_loans_tenant_id       ON loans(tenant_id);

-- Partial index: delinquent loans (most common filter for risk monitoring)
CREATE INDEX idx_loans_delinquent      ON loans(days_past_due, loan_segment)
    WHERE days_past_due > 0;

-- ─────────────────────────────────────────────────────────────
-- PAYMENT PLANS
-- ─────────────────────────────────────────────────────────────

CREATE TABLE payment_plans (
    id                      BIGSERIAL          PRIMARY KEY,
    loan_account_number     VARCHAR(32)        NOT NULL REFERENCES loans(loan_account_number) ON DELETE CASCADE,
    loan_segment            loan_segment       NOT NULL,
    installment_number      INT                NOT NULL,
    scheduled_payment_date  DATE               NOT NULL,
    actual_payment_date     DATE,
    installment_amount      BIGINT             NOT NULL,
    principal_component     BIGINT             NOT NULL,
    interest_component      NUMERIC(16,2)      NOT NULL DEFAULT 0,
    kkdf_component          NUMERIC(16,2)      NOT NULL DEFAULT 0,
    bsmv_component          NUMERIC(16,2)      NOT NULL DEFAULT 0,
    installment_status      installment_status NOT NULL DEFAULT 'A',
    remaining_principal     BIGINT             NOT NULL DEFAULT 0,
    remaining_interest      NUMERIC(16,2)      NOT NULL DEFAULT 0,
    remaining_kkdf          NUMERIC(16,2)      NOT NULL DEFAULT 0,
    remaining_bsmv          NUMERIC(16,2)      NOT NULL DEFAULT 0,

    loaded_at               TIMESTAMPTZ        NOT NULL DEFAULT NOW(),

    UNIQUE (loan_account_number, installment_number)
);

CREATE INDEX idx_pp_loan           ON payment_plans(loan_account_number);
CREATE INDEX idx_pp_scheduled_date ON payment_plans(scheduled_payment_date);
CREATE INDEX idx_pp_status         ON payment_plans(installment_status);
CREATE INDEX idx_pp_segment        ON payment_plans(loan_segment);

-- ─────────────────────────────────────────────────────────────
-- DATA QUALITY CHECKS LOG
-- ─────────────────────────────────────────────────────────────

CREATE TABLE dq_checks (
    id             BIGSERIAL   PRIMARY KEY,
    run_date       DATE        NOT NULL DEFAULT CURRENT_DATE,
    check_name     VARCHAR(128) NOT NULL,
    segment        VARCHAR(32) NOT NULL,
    affected_count BIGINT      NOT NULL,
    total_count    BIGINT      NOT NULL,
    severity       dq_severity NOT NULL,
    description    TEXT        NOT NULL,
    sample_ids     TEXT[],     -- up to 10 affected loan IDs for quick investigation
    resolved       BOOLEAN     NOT NULL DEFAULT FALSE,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_dq_run_date  ON dq_checks(run_date DESC);
CREATE INDEX idx_dq_severity  ON dq_checks(severity);
CREATE INDEX idx_dq_resolved  ON dq_checks(resolved) WHERE NOT resolved;

-- ─────────────────────────────────────────────────────────────
-- PORTFOLIO DAILY SNAPSHOTS (for trend analysis)
-- ─────────────────────────────────────────────────────────────

CREATE TABLE portfolio_snapshots (
    snapshot_date               DATE        NOT NULL,
    loan_segment                VARCHAR(16) NOT NULL,
    total_loans                 INT         NOT NULL,
    total_origination           BIGINT      NOT NULL,
    total_outstanding           BIGINT      NOT NULL,
    delinquent_loans            INT         NOT NULL,
    delinquency_rate            NUMERIC(6,4),
    npl_loans                   INT         NOT NULL DEFAULT 0,  -- >90 DPD
    avg_interest_rate           NUMERIC(8,4),
    PRIMARY KEY (snapshot_date, loan_segment)
);

-- ─────────────────────────────────────────────────────────────
-- TRIGGERS: auto-update updated_at
-- ─────────────────────────────────────────────────────────────

CREATE OR REPLACE FUNCTION set_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_loans_updated_at
    BEFORE UPDATE ON loans
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TRIGGER trg_users_updated_at
    BEFORE UPDATE ON users
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- ─────────────────────────────────────────────────────────────
-- VIEWS
-- ─────────────────────────────────────────────────────────────

-- DPD aging view
CREATE VIEW v_dpd_aging AS
SELECT
    loan_segment,
    CASE
        WHEN days_past_due = 0          THEN '1_Current'
        WHEN days_past_due <= 30        THEN '2_1-30 DPD'
        WHEN days_past_due <= 60        THEN '3_31-60 DPD'
        WHEN days_past_due <= 90        THEN '4_61-90 DPD'
        WHEN days_past_due <= 120       THEN '5_91-120 DPD'
        WHEN days_past_due <= 180       THEN '6_121-180 DPD'
        ELSE                                 '7_180+ DPD'
    END                                 AS dpd_bucket,
    COUNT(*)                            AS loan_count,
    SUM(outstanding_principal_balance)  AS outstanding_balance,
    ROUND(AVG(outstanding_principal_balance))  AS avg_outstanding
FROM loans
GROUP BY 1, 2
ORDER BY 1, 2;

-- Collection ratio view
CREATE VIEW v_collection_ratio AS
SELECT
    pp.loan_segment,
    DATE_TRUNC('month', pp.scheduled_payment_date)         AS payment_month,
    COUNT(*)                                               AS total_installments,
    COUNT(*) FILTER (WHERE pp.installment_status = 'K')    AS paid_installments,
    SUM(pp.installment_amount)                             AS total_amount_due,
    SUM(pp.installment_amount) FILTER (WHERE pp.installment_status = 'K') AS amount_collected,
    ROUND(
        100.0 * SUM(pp.installment_amount) FILTER (WHERE pp.installment_status = 'K')
        / NULLIF(SUM(pp.installment_amount), 0), 2
    )                                                      AS collection_rate_pct
FROM payment_plans pp
GROUP BY 1, 2
ORDER BY 1, 2;

-- Installment count consistency check view
CREATE VIEW v_installment_consistency AS
SELECT
    l.loan_segment,
    l.loan_account_number,
    l.total_installment_count,
    l.paid_installment_count,
    l.outstanding_installment_count,
    l.total_installment_count - (l.paid_installment_count + l.outstanding_installment_count) AS diff,
    COUNT(pp.installment_number) AS actual_plan_rows
FROM loans l
LEFT JOIN payment_plans pp ON pp.loan_account_number = l.loan_account_number
GROUP BY 1, 2, 3, 4, 5, 6
HAVING l.total_installment_count != (l.paid_installment_count + l.outstanding_installment_count)
ORDER BY ABS(l.total_installment_count - (l.paid_installment_count + l.outstanding_installment_count)) DESC;
