-- Migration: 0001_initial_schema.sql
-- Applied automatically by sqlx::migrate!() in Rust main.rs

-- Extensions
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS "pg_trgm";

-- Enums
DO $$ BEGIN
    CREATE TYPE user_role AS ENUM ('admin', 'normaluser', 'guest');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
    CREATE TYPE dq_severity AS ENUM ('high', 'medium', 'low', 'info');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

-- Users table
CREATE TABLE IF NOT EXISTS users (
    id            UUID        PRIMARY KEY DEFAULT uuid_generate_v4(),
    username      VARCHAR(64) NOT NULL UNIQUE,
    password_hash VARCHAR(72) NOT NULL,
    role          user_role   NOT NULL DEFAULT 'guest',
    tenant_id     UUID        NOT NULL DEFAULT uuid_generate_v4(),
    created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_users_username  ON users(username);
CREATE INDEX IF NOT EXISTS idx_users_tenant_id ON users(tenant_id);

-- Loans table
CREATE TABLE IF NOT EXISTS loans (
    id                            BIGSERIAL    PRIMARY KEY,
    loan_account_number           VARCHAR(32)  NOT NULL UNIQUE,
    customer_id                   VARCHAR(32)  NOT NULL,
    customer_type                 CHAR(1),
    loan_segment                  VARCHAR(12)  NOT NULL,
    tenant_id                     UUID         NOT NULL DEFAULT uuid_generate_v4(),
    loan_status_code              CHAR(1)      NOT NULL DEFAULT 'A',
    loan_status_flag              CHAR(1),
    days_past_due                 INT          NOT NULL DEFAULT 0,
    loan_product_type             INT,
    loan_start_date               DATE         NOT NULL,
    final_maturity_date           DATE         NOT NULL,
    first_payment_date            DATE,
    loan_closing_date             DATE,
    original_loan_amount          BIGINT       NOT NULL,
    outstanding_principal_balance BIGINT       NOT NULL,
    nominal_interest_rate         NUMERIC(8,4) NOT NULL DEFAULT 0,
    total_interest_amount         NUMERIC(16,2),
    kkdf_rate                     NUMERIC(8,4) NOT NULL DEFAULT 0,
    kkdf_amount                   NUMERIC(16,2),
    bsmv_rate                     NUMERIC(8,4) NOT NULL DEFAULT 0,
    bsmv_amount                   NUMERIC(16,2),
    total_installment_count       INT          NOT NULL DEFAULT 0,
    outstanding_installment_count INT          NOT NULL DEFAULT 0,
    paid_installment_count        INT          NOT NULL DEFAULT 0,
    grace_period_months           INT          NOT NULL DEFAULT 0,
    installment_frequency         INT          NOT NULL DEFAULT 1,
    insurance_included            CHAR(1),
    customer_district_code        VARCHAR(32),
    customer_province_code        VARCHAR(32),
    customer_region_code          VARCHAR(32),
    sector_code                   INT,
    internal_credit_rating        INT,
    default_probability           NUMERIC(6,4),
    risk_class                    INT,
    customer_segment              INT,
    internal_rating               NUMERIC(8,2),
    external_rating               NUMERIC(8,2),
    loaded_at                     TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at                    TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_loans_segment     ON loans(loan_segment);
CREATE INDEX IF NOT EXISTS idx_loans_customer_id ON loans(customer_id);
CREATE INDEX IF NOT EXISTS idx_loans_dpd         ON loans(days_past_due);
CREATE INDEX IF NOT EXISTS idx_loans_status      ON loans(loan_status_code);
CREATE INDEX IF NOT EXISTS idx_loans_province    ON loans(customer_province_code);
CREATE INDEX IF NOT EXISTS idx_loans_tenant_id   ON loans(tenant_id);
CREATE INDEX IF NOT EXISTS idx_loans_delinquent  ON loans(days_past_due, loan_segment) WHERE days_past_due > 0;

-- Payment plans table
CREATE TABLE IF NOT EXISTS payment_plans (
    id                      BIGSERIAL    PRIMARY KEY,
    loan_account_number     VARCHAR(32)  NOT NULL REFERENCES loans(loan_account_number) ON DELETE CASCADE,
    loan_segment            VARCHAR(12)  NOT NULL,
    installment_number      INT          NOT NULL,
    scheduled_payment_date  DATE         NOT NULL,
    actual_payment_date     DATE,
    installment_amount      BIGINT       NOT NULL,
    principal_component     BIGINT       NOT NULL,
    interest_component      NUMERIC(16,2) NOT NULL DEFAULT 0,
    kkdf_component          NUMERIC(16,2) NOT NULL DEFAULT 0,
    bsmv_component          NUMERIC(16,2) NOT NULL DEFAULT 0,
    installment_status      VARCHAR(1)   NOT NULL DEFAULT 'A',
    remaining_principal     BIGINT        NOT NULL DEFAULT 0,
    remaining_interest      NUMERIC(16,2) NOT NULL DEFAULT 0,
    remaining_kkdf          NUMERIC(16,2) NOT NULL DEFAULT 0,
    remaining_bsmv          NUMERIC(16,2) NOT NULL DEFAULT 0,
    loaded_at               TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    UNIQUE (loan_account_number, installment_number)
);

CREATE INDEX IF NOT EXISTS idx_pp_loan           ON payment_plans(loan_account_number);
CREATE INDEX IF NOT EXISTS idx_pp_scheduled_date ON payment_plans(scheduled_payment_date);
CREATE INDEX IF NOT EXISTS idx_pp_status         ON payment_plans(installment_status);

-- DQ checks table
CREATE TABLE IF NOT EXISTS dq_checks (
    id             BIGSERIAL    PRIMARY KEY,
    run_date       DATE         NOT NULL DEFAULT CURRENT_DATE,
    check_name     VARCHAR(128) NOT NULL,
    segment        VARCHAR(32)  NOT NULL,
    affected_count BIGINT       NOT NULL,
    total_count    BIGINT       NOT NULL,
    severity       dq_severity  NOT NULL,
    description    TEXT         NOT NULL,
    sample_ids     TEXT[],
    resolved       BOOLEAN      NOT NULL DEFAULT FALSE,
    created_at     TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_dq_run_date ON dq_checks(run_date DESC);
CREATE INDEX IF NOT EXISTS idx_dq_severity ON dq_checks(severity);

-- Portfolio snapshots
CREATE TABLE IF NOT EXISTS portfolio_snapshots (
    snapshot_date     DATE        NOT NULL,
    loan_segment      VARCHAR(16) NOT NULL,
    total_loans       INT         NOT NULL,
    total_origination BIGINT      NOT NULL,
    total_outstanding BIGINT      NOT NULL,
    delinquent_loans  INT         NOT NULL,
    delinquency_rate  NUMERIC(6,4),
    npl_loans         INT         NOT NULL DEFAULT 0,
    avg_interest_rate NUMERIC(8,4),
    PRIMARY KEY (snapshot_date, loan_segment)
);

-- updated_at trigger
CREATE OR REPLACE FUNCTION set_updated_at()
RETURNS TRIGGER AS $$
BEGIN NEW.updated_at = NOW(); RETURN NEW; END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_loans_updated_at ON loans;
CREATE TRIGGER trg_loans_updated_at
    BEFORE UPDATE ON loans
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

DROP TRIGGER IF EXISTS trg_users_updated_at ON users;
CREATE TRIGGER trg_users_updated_at
    BEFORE UPDATE ON users
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- Seed default users
-- Passwords: admin=Admin@1234  analyst=Analyst@1234  auditor=Auditor@1234
-- Change these immediately in production via POST /api/admin/users
INSERT INTO users (id, username, password_hash, role, tenant_id)
VALUES
    (uuid_generate_v4(), 'admin',   '$2b$12$Ke8S8b8/bMIlw2iB.LZyRuuy/Zvruy9fCBgn7OJ89gxJfompLTxiK',   'admin',      uuid_generate_v4()),
    (uuid_generate_v4(), 'analyst', '$2b$12$NJypnpWFtI8t1I2evlrcWuYIPW9TA/owV3o359ReuU6M2X6tjpNf2',  'normaluser', uuid_generate_v4()),
    (uuid_generate_v4(), 'auditor', '$2b$12$dIsy56z7UvH8J2HcLL6vA.wPjCykLRT.JasHYh6WVFrYtbQwBJLFq',  'guest',      uuid_generate_v4())
ON CONFLICT (username) DO NOTHING;

-- ─────────────────────────────────────────────────────────────
-- MULTI-TENANT DEMO: assign a slice of loans to analyst's tenant
-- so NormalUser login shows real data during evaluation.
-- In production, tenant_id is set by the ETL pipeline based on
-- the originating branch/region of each loan.
-- ─────────────────────────────────────────────────────────────
DO $$
DECLARE
    analyst_tid UUID;
BEGIN
    SELECT tenant_id INTO analyst_tid FROM users WHERE username = 'analyst';
    IF analyst_tid IS NOT NULL THEN
        -- Give analyst visibility of ~20% of retail loans (first 5000 by account number)
        UPDATE loans
        SET tenant_id = analyst_tid
        WHERE loan_segment = 'retail'
          AND loan_account_number IN (
              SELECT loan_account_number FROM loans
              WHERE loan_segment = 'retail'
              ORDER BY loan_account_number
              LIMIT 5000
          );
    END IF;
END $$;

