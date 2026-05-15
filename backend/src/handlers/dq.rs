use crate::{models::Claims, AppState};
use actix_web::{web, HttpRequest, HttpResponse};

/// Data quality issues report — Admin only.
#[utoipa::path(
    get, path = "/api/dq/report",
    tag = "dq",
    security(("bearer_auth" = [])),
    responses(
        (status = 200, description = "List of DQ issues ordered by severity"),
        (status = 401, description = "Unauthorized"),
        (status = 403, description = "Admin role required"),
    )
)]
pub async fn get_dq_report(req: HttpRequest, state: web::Data<AppState>) -> HttpResponse {
    let c = match req.extensions().get::<Claims>().cloned() {
        Some(c) => c,
        None => return HttpResponse::Unauthorized().finish(),
    };
    if c.role != "admin" {
        return HttpResponse::Forbidden()
            .json(serde_json::json!({ "error": "Admin role required for DQ report" }));
    }

    // Fetch the most recent run_date's checks.
    // pct_affected is computed in Rust to avoid NUMERIC→f64 casting issues.
    let rows = sqlx::query!(
        r#"
        SELECT
            check_name,
            segment,
            affected_count,
            total_count,
            severity::text  AS "severity!",
            description
        FROM dq_checks
        WHERE run_date = (SELECT MAX(run_date) FROM dq_checks)
        ORDER BY
            CASE severity::text
                WHEN 'high'   THEN 1
                WHEN 'medium' THEN 2
                WHEN 'low'    THEN 3
                ELSE 4
            END,
            affected_count DESC
        "#
    )
    .fetch_all(&state.db)
    .await;

    match rows {
        Ok(r) => HttpResponse::Ok().json(
            r.iter()
                .map(|row| {
                    let pct = if row.total_count > 0 {
                        (row.affected_count as f64 / row.total_count as f64 * 100.0 * 100.0)
                            .round()
                            / 100.0
                    } else {
                        0.0
                    };
                    serde_json::json!({
                        "check_name":     row.check_name,
                        "segment":        row.segment,
                        "affected_count": row.affected_count,
                        "total_count":    row.total_count,
                        "pct_affected":   pct,
                        "severity":       row.severity,
                        "description":    row.description,
                    })
                })
                .collect::<Vec<_>>(),
        ),
        Err(e) => {
            tracing::error!("get_dq_report: {}", e);
            HttpResponse::InternalServerError()
                .json(serde_json::json!({ "error": "Query failed" }))
        }
    }
}
