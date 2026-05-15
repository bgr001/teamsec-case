use crate::{models::Claims, AppState};
use actix_web::{web, HttpRequest, HttpResponse};
use uuid::Uuid;

fn claims(req: &HttpRequest) -> Option<Claims> {
    req.extensions().get::<Claims>().cloned()
}

// ── GET /api/portfolio/summary ────────────────────────────────────────────────

#[utoipa::path(
    get, path = "/api/portfolio/summary",
    tag = "portfolio",
    security(("bearer_auth" = [])),
    responses(
        (status = 200, description = "Aggregated portfolio KPIs"),
        (status = 401, description = "Unauthorized"),
    )
)]
pub async fn get_summary(req: HttpRequest, state: web::Data<AppState>) -> HttpResponse {
    let c = match claims(&req) {
        Some(c) => c,
        None => return HttpResponse::Unauthorized().finish(),
    };

    // Admin sees everything; NormalUser scoped to their tenant; Guest forbidden
    // Guest gets read-only access to summary (no loan-level detail)
    // Build query dynamically to support optional tenant filtering
    let (sql, tenant_id_opt): (&str, Option<Uuid>) = if c.role == "admin" {
        (
            r#"
            SELECT
                COUNT(*)::bigint                                           AS total_loans,
                COALESCE(SUM(original_loan_amount), 0)::bigint            AS total_origination,
                COALESCE(SUM(outstanding_principal_balance), 0)::bigint   AS total_outstanding,
                COUNT(*) FILTER (WHERE loan_segment = 'retail')::bigint   AS retail_loans,
                COUNT(*) FILTER (WHERE loan_segment = 'commercial')::bigint AS commercial_loans,
                COUNT(*) FILTER (WHERE days_past_due > 0)::bigint         AS delinquent_loans,
                COALESCE(AVG(nominal_interest_rate) FILTER (WHERE loan_segment = 'retail'), 0)::float8  AS avg_rate_retail,
                COALESCE(AVG(nominal_interest_rate) FILTER (WHERE loan_segment = 'commercial'), 0)::float8 AS avg_rate_commercial
            FROM loans
            "#,
            None,
        )
    } else {
        (
            r#"
            SELECT
                COUNT(*)::bigint                                           AS total_loans,
                COALESCE(SUM(original_loan_amount), 0)::bigint            AS total_origination,
                COALESCE(SUM(outstanding_principal_balance), 0)::bigint   AS total_outstanding,
                COUNT(*) FILTER (WHERE loan_segment = 'retail')::bigint   AS retail_loans,
                COUNT(*) FILTER (WHERE loan_segment = 'commercial')::bigint AS commercial_loans,
                COUNT(*) FILTER (WHERE days_past_due > 0)::bigint         AS delinquent_loans,
                COALESCE(AVG(nominal_interest_rate) FILTER (WHERE loan_segment = 'retail'), 0)::float8  AS avg_rate_retail,
                COALESCE(AVG(nominal_interest_rate) FILTER (WHERE loan_segment = 'commercial'), 0)::float8 AS avg_rate_commercial
            FROM loans
            WHERE tenant_id = $1
            "#,
            Some(Uuid::parse_str(&c.tenant_id).unwrap_or_default()),
        )
    };

    let result = if let Some(tid) = tenant_id_opt {
        sqlx::query!(
            r#"
            SELECT
                COUNT(*)::bigint                                           AS "total_loans!",
                COALESCE(SUM(original_loan_amount), 0)::bigint            AS "total_origination!",
                COALESCE(SUM(outstanding_principal_balance), 0)::bigint   AS "total_outstanding!",
                COUNT(*) FILTER (WHERE loan_segment = 'retail')::bigint   AS "retail_loans!",
                COUNT(*) FILTER (WHERE loan_segment = 'commercial')::bigint AS "commercial_loans!",
                COUNT(*) FILTER (WHERE days_past_due > 0)::bigint         AS "delinquent_loans!",
                COALESCE(AVG(nominal_interest_rate) FILTER (WHERE loan_segment = 'retail'), 0)::float8   AS "avg_rate_retail!",
                COALESCE(AVG(nominal_interest_rate) FILTER (WHERE loan_segment = 'commercial'), 0)::float8 AS "avg_rate_commercial!"
            FROM loans WHERE tenant_id = $1
            "#,
            tid
        )
        .fetch_one(&state.db)
        .await
        .map(|r| serde_json::json!({
            "total_loans": r.total_loans,
            "total_origination": r.total_origination,
            "total_outstanding": r.total_outstanding,
            "retail_loans": r.retail_loans,
            "commercial_loans": r.commercial_loans,
            "delinquent_loans": r.delinquent_loans,
            "delinquency_rate": if r.total_loans > 0 { r.delinquent_loans as f64 / r.total_loans as f64 } else { 0.0 },
            "avg_interest_rate_retail": r.avg_rate_retail,
            "avg_interest_rate_commercial": r.avg_rate_commercial,
        }))
    } else {
        sqlx::query!(
            r#"
            SELECT
                COUNT(*)::bigint                                           AS "total_loans!",
                COALESCE(SUM(original_loan_amount), 0)::bigint            AS "total_origination!",
                COALESCE(SUM(outstanding_principal_balance), 0)::bigint   AS "total_outstanding!",
                COUNT(*) FILTER (WHERE loan_segment = 'retail')::bigint   AS "retail_loans!",
                COUNT(*) FILTER (WHERE loan_segment = 'commercial')::bigint AS "commercial_loans!",
                COUNT(*) FILTER (WHERE days_past_due > 0)::bigint         AS "delinquent_loans!",
                COALESCE(AVG(nominal_interest_rate) FILTER (WHERE loan_segment = 'retail'), 0)::float8   AS "avg_rate_retail!",
                COALESCE(AVG(nominal_interest_rate) FILTER (WHERE loan_segment = 'commercial'), 0)::float8 AS "avg_rate_commercial!"
            FROM loans
            "#
        )
        .fetch_one(&state.db)
        .await
        .map(|r| serde_json::json!({
            "total_loans": r.total_loans,
            "total_origination": r.total_origination,
            "total_outstanding": r.total_outstanding,
            "retail_loans": r.retail_loans,
            "commercial_loans": r.commercial_loans,
            "delinquent_loans": r.delinquent_loans,
            "delinquency_rate": if r.total_loans > 0 { r.delinquent_loans as f64 / r.total_loans as f64 } else { 0.0 },
            "avg_interest_rate_retail": r.avg_rate_retail,
            "avg_interest_rate_commercial": r.avg_rate_commercial,
        }))
    };

    match result {
        Ok(json) => HttpResponse::Ok().json(json),
        Err(e) => {
            tracing::error!("get_summary: {}", e);
            HttpResponse::InternalServerError().json(serde_json::json!({ "error": "Query failed" }))
        }
    }
}

// ── GET /api/portfolio/loans ──────────────────────────────────────────────────

#[derive(serde::Deserialize)]
pub struct LoansQuery {
    pub segment:   Option<String>,
    pub page:      Option<i64>,
    pub page_size: Option<i64>,
}

#[utoipa::path(
    get, path = "/api/portfolio/loans",
    tag = "portfolio",
    security(("bearer_auth" = [])),
    params(
        ("segment"   = Option<String>, Query, description = "Filter: retail | commercial | all"),
        ("page"      = Option<i64>,    Query, description = "Page number (default 1)"),
        ("page_size" = Option<i64>,    Query, description = "Rows per page (max 200, default 50)"),
    ),
    responses(
        (status = 200, description = "Paginated loan list"),
        (status = 401, description = "Unauthorized"),
        (status = 403, description = "Forbidden (Guest role)"),
    )
)]
pub async fn get_loans(
    req: HttpRequest,
    state: web::Data<AppState>,
    query: web::Query<LoansQuery>,
) -> HttpResponse {
    let c = match claims(&req) {
        Some(c) => c,
        None => return HttpResponse::Unauthorized().finish(),
    };
    if c.role == "guest" {
        return HttpResponse::Forbidden()
            .json(serde_json::json!({ "error": "Guests cannot list loans" }));
    }

    let page      = query.page.unwrap_or(1).max(1);
    let page_size = query.page_size.unwrap_or(50).min(200);
    let offset    = (page - 1) * page_size;
    let segment   = query.segment.clone().unwrap_or_else(|| "all".into());

    // Build WHERE clauses
    let seg_clause = match segment.as_str() {
        "retail"     => "AND loan_segment = 'retail'",
        "commercial" => "AND loan_segment = 'commercial'",
        _            => "",
    };

    // Tenant filter for non-admins enforced via separate parameterised queries
    let is_admin = c.role == "admin";
    let tid = Uuid::parse_str(&c.tenant_id).unwrap_or_default();

    // We use sqlx::query (dynamic) because WHERE clauses vary by role.
    // Type-safety is maintained by explicitly casting all columns.
    let sql_admin = format!(
        r#"
        SELECT
            loan_account_number, customer_id, customer_type,
            loan_status_code, days_past_due, loan_segment,
            original_loan_amount, outstanding_principal_balance,
            nominal_interest_rate::float8 AS nominal_interest_rate,
            total_installment_count, paid_installment_count,
            loan_start_date::text, final_maturity_date::text
        FROM loans
        WHERE 1=1 {seg}
        ORDER BY days_past_due DESC, original_loan_amount DESC
        LIMIT {ps} OFFSET {off}
        "#,
        seg = seg_clause,
        ps  = page_size,
        off = offset,
    );

    let sql_tenant = format!(
        r#"
        SELECT
            loan_account_number, customer_id, customer_type,
            loan_status_code, days_past_due, loan_segment,
            original_loan_amount, outstanding_principal_balance,
            nominal_interest_rate::float8 AS nominal_interest_rate,
            total_installment_count, paid_installment_count,
            loan_start_date::text, final_maturity_date::text
        FROM loans
        WHERE tenant_id = $1 {seg}
        ORDER BY days_past_due DESC, original_loan_amount DESC
        LIMIT {ps} OFFSET {off}
        "#,
        seg = seg_clause,
        ps  = page_size,
        off = offset,
    );

    let rows: Result<Vec<serde_json::Value>, sqlx::Error> = if is_admin {
        sqlx::query(&sql_admin)
            .fetch_all(&state.db)
            .await
            .map(|rows| rows.iter().map(loan_row_to_json).collect())
    } else {
        sqlx::query(&sql_tenant)
            .bind(tid)
            .fetch_all(&state.db)
            .await
            .map(|rows| rows.iter().map(loan_row_to_json).collect())
    };

    match rows {
        Ok(data) => HttpResponse::Ok().json(serde_json::json!({
            "page": page,
            "page_size": page_size,
            "data": data,
        })),
        Err(e) => {
            tracing::error!("get_loans: {}", e);
            HttpResponse::InternalServerError().json(serde_json::json!({ "error": "Query failed" }))
        }
    }
}

fn loan_row_to_json(row: &sqlx::postgres::PgRow) -> serde_json::Value {
    use sqlx::Row;
    serde_json::json!({
        "loan_account_number":         row.try_get::<String,  _>("loan_account_number").unwrap_or_default(),
        "customer_id":                 row.try_get::<String,  _>("customer_id").unwrap_or_default(),
        "customer_type":               row.try_get::<Option<String>, _>("customer_type").unwrap_or(None),
        "loan_status_code":            row.try_get::<String,  _>("loan_status_code").unwrap_or_default(),
        "days_past_due":               row.try_get::<i32,     _>("days_past_due").unwrap_or(0),
        "loan_segment":                row.try_get::<String,  _>("loan_segment").unwrap_or_default(),
        "original_loan_amount":        row.try_get::<i64,     _>("original_loan_amount").unwrap_or(0),
        "outstanding_principal_balance": row.try_get::<i64,   _>("outstanding_principal_balance").unwrap_or(0),
        "nominal_interest_rate":       row.try_get::<f64,     _>("nominal_interest_rate").unwrap_or(0.0),
        "total_installment_count":     row.try_get::<i32,     _>("total_installment_count").unwrap_or(0),
        "paid_installment_count":      row.try_get::<i32,     _>("paid_installment_count").unwrap_or(0),
        "loan_start_date":             row.try_get::<String,  _>("loan_start_date").unwrap_or_default(),
        "final_maturity_date":         row.try_get::<String,  _>("final_maturity_date").unwrap_or_default(),
    })
}

// ── GET /api/portfolio/delinquency ────────────────────────────────────────────

#[utoipa::path(
    get, path = "/api/portfolio/delinquency",
    tag = "portfolio",
    security(("bearer_auth" = [])),
    responses(
        (status = 200, description = "DPD aging buckets per segment"),
        (status = 401, description = "Unauthorized"),
        (status = 403, description = "Forbidden (Guest role)"),
    )
)]
pub async fn get_delinquency(req: HttpRequest, state: web::Data<AppState>) -> HttpResponse {
    let c = match claims(&req) {
        Some(c) => c,
        None => return HttpResponse::Unauthorized().finish(),
    };
    // Guest: read-only access allowed
    let rows = sqlx::query!(
        r#"
        SELECT
            CASE
                WHEN days_past_due = 0   THEN 'Current'
                WHEN days_past_due <= 30  THEN '1-30 DPD'
                WHEN days_past_due <= 60  THEN '31-60 DPD'
                WHEN days_past_due <= 90  THEN '61-90 DPD'
                WHEN days_past_due <= 120 THEN '91-120 DPD'
                WHEN days_past_due <= 180 THEN '121-180 DPD'
                ELSE '180+ DPD'
            END                                     AS "bucket!",
            loan_segment                            AS "loan_segment!",
            COUNT(*)::bigint                        AS "loan_count!",
            SUM(outstanding_principal_balance)::bigint AS "outstanding_balance!"
        FROM loans
        GROUP BY 1, 2
        ORDER BY
            CASE CASE
                WHEN days_past_due = 0   THEN 'Current'
                WHEN days_past_due <= 30  THEN '1-30 DPD'
                WHEN days_past_due <= 60  THEN '31-60 DPD'
                WHEN days_past_due <= 90  THEN '61-90 DPD'
                WHEN days_past_due <= 120 THEN '91-120 DPD'
                WHEN days_past_due <= 180 THEN '121-180 DPD'
                ELSE '180+ DPD'
            END
                WHEN 'Current'     THEN 1
                WHEN '1-30 DPD'    THEN 2
                WHEN '31-60 DPD'   THEN 3
                WHEN '61-90 DPD'   THEN 4
                WHEN '91-120 DPD'  THEN 5
                WHEN '121-180 DPD' THEN 6
                ELSE 7
            END, loan_segment
        "#
    )
    .fetch_all(&state.db)
    .await;

    match rows {
        Ok(r) => HttpResponse::Ok().json(r.iter().map(|row| serde_json::json!({
            "bucket":              row.bucket,
            "loan_segment":        row.loan_segment,
            "loan_count":          row.loan_count,
            "outstanding_balance": row.outstanding_balance,
        })).collect::<Vec<_>>()),
        Err(e) => {
            tracing::error!("get_delinquency: {}", e);
            HttpResponse::InternalServerError().json(serde_json::json!({ "error": "Query failed" }))
        }
    }
}

// ── GET /api/portfolio/loans/{loan_id} ────────────────────────────────────────

#[utoipa::path(
    get, path = "/api/portfolio/loans/{loan_id}",
    tag = "portfolio",
    security(("bearer_auth" = [])),
    params(("loan_id" = String, Path, description = "Loan account number")),
    responses(
        (status = 200, description = "Loan detail"),
        (status = 404, description = "Loan not found"),
        (status = 401, description = "Unauthorized"),
    )
)]
pub async fn get_loan_detail(
    req: HttpRequest,
    state: web::Data<AppState>,
    path: web::Path<String>,
) -> HttpResponse {
    let c = match claims(&req) {
        Some(c) => c,
        None => return HttpResponse::Unauthorized().finish(),
    };
    if c.role == "guest" {
        return HttpResponse::Forbidden()
            .json(serde_json::json!({ "error": "Guests cannot view loan details" }));
    }

    let loan_id = path.into_inner();
    let row = sqlx::query!(
        r#"
        SELECT
            loan_account_number, customer_id, loan_segment,
            loan_status_code, days_past_due,
            original_loan_amount, outstanding_principal_balance,
            nominal_interest_rate::float8 AS nominal_interest_rate,
            total_interest_amount::float8 AS total_interest_amount,
            kkdf_rate::float8, bsmv_rate::float8,
            total_installment_count, paid_installment_count,
            outstanding_installment_count, grace_period_months,
            loan_start_date::text, final_maturity_date::text,
            insurance_included, customer_province_code,
            customer_region_code, sector_code, risk_class,
            default_probability::float8 AS default_probability,
            tenant_id
        FROM loans
        WHERE loan_account_number = $1
        "#,
        loan_id
    )
    .fetch_optional(&state.db)
    .await;

    match row {
        Ok(Some(l)) => {
            // NormalUser can only see their own tenant's loans
            if c.role == "normaluser"
                && l.tenant_id.to_string() != c.tenant_id
            {
                return HttpResponse::Forbidden()
                    .json(serde_json::json!({ "error": "Access denied" }));
            }
            HttpResponse::Ok().json(serde_json::json!({
                "loan_account_number":          l.loan_account_number,
                "customer_id":                  l.customer_id,
                "loan_segment":                 l.loan_segment,
                "loan_status_code":             l.loan_status_code,
                "days_past_due":                l.days_past_due,
                "original_loan_amount":         l.original_loan_amount,
                "outstanding_principal_balance":l.outstanding_principal_balance,
                "nominal_interest_rate":        l.nominal_interest_rate,
                "total_interest_amount":        l.total_interest_amount,
                "kkdf_rate":                    l.kkdf_rate,
                "bsmv_rate":                    l.bsmv_rate,
                "total_installment_count":      l.total_installment_count,
                "paid_installment_count":       l.paid_installment_count,
                "outstanding_installment_count":l.outstanding_installment_count,
                "grace_period_months":          l.grace_period_months,
                "loan_start_date":              l.loan_start_date,
                "final_maturity_date":          l.final_maturity_date,
                "insurance_included":           l.insurance_included,
                "customer_province_code":       l.customer_province_code,
                "customer_region_code":         l.customer_region_code,
                "sector_code":                  l.sector_code,
                "risk_class":                   l.risk_class,
                "default_probability":          l.default_probability,
            }))
        }
        Ok(None) => HttpResponse::NotFound()
            .json(serde_json::json!({ "error": "Loan not found" })),
        Err(e) => {
            tracing::error!("get_loan_detail: {}", e);
            HttpResponse::InternalServerError()
                .json(serde_json::json!({ "error": "Query failed" }))
        }
    }
}
