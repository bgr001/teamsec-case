use crate::{models::Claims, AppState};
use actix_web::{web, HttpRequest, HttpResponse};

/// Retrieve the full payment schedule for a loan.
#[utoipa::path(
    get, path = "/api/payments/{loan_id}",
    tag = "payments",
    security(("bearer_auth" = [])),
    params(
        ("loan_id" = String, Path, description = "Loan account number"),
    ),
    responses(
        (status = 200, description = "List of installments"),
        (status = 401, description = "Unauthorized"),
        (status = 403, description = "Forbidden"),
        (status = 404, description = "Loan not found"),
    )
)]
pub async fn get_payment_schedule(
    req: HttpRequest,
    state: web::Data<AppState>,
    path: web::Path<String>,
) -> HttpResponse {
    let c = match req.extensions().get::<Claims>().cloned() {
        Some(c) => c,
        None => return HttpResponse::Unauthorized().finish(),
    };
    if c.role == "guest" {
        return HttpResponse::Forbidden()
            .json(serde_json::json!({ "error": "Guests cannot view payment schedules" }));
    }

    let loan_id = path.into_inner();

    // Verify the loan exists and check tenant access for normaluser
    let loan_tenant = sqlx::query!(
        "SELECT tenant_id FROM loans WHERE loan_account_number = $1",
        loan_id
    )
    .fetch_optional(&state.db)
    .await;

    match loan_tenant {
        Ok(None) => {
            return HttpResponse::NotFound()
                .json(serde_json::json!({ "error": "Loan not found" }))
        }
        Ok(Some(row)) if c.role == "normaluser"
            && row.tenant_id.to_string() != c.tenant_id =>
        {
            return HttpResponse::Forbidden()
                .json(serde_json::json!({ "error": "Access denied" }));
        }
        Err(e) => {
            tracing::error!("payment_schedule tenant check: {}", e);
            return HttpResponse::InternalServerError()
                .json(serde_json::json!({ "error": "Query failed" }));
        }
        _ => {}
    }

    let rows = sqlx::query!(
        r#"
        SELECT
            loan_account_number,
            installment_number,
            scheduled_payment_date::text   AS "scheduled_payment_date!",
            actual_payment_date::text      AS actual_payment_date,
            installment_amount,
            principal_component,
            interest_component::float8     AS "interest_component!",
            kkdf_component::float8         AS "kkdf_component!",
            bsmv_component::float8         AS "bsmv_component!",
            installment_status,
            remaining_principal,
            remaining_interest::float8     AS "remaining_interest!",
            remaining_kkdf::float8         AS "remaining_kkdf!",
            remaining_bsmv::float8         AS "remaining_bsmv!"
        FROM payment_plans
        WHERE loan_account_number = $1
        ORDER BY installment_number
        "#,
        loan_id
    )
    .fetch_all(&state.db)
    .await;

    match rows {
        Ok(r) => HttpResponse::Ok().json(
            r.iter()
                .map(|p| serde_json::json!({
                    "loan_account_number":   p.loan_account_number,
                    "installment_number":    p.installment_number,
                    "scheduled_payment_date":p.scheduled_payment_date,
                    "actual_payment_date":   p.actual_payment_date,
                    "installment_amount":    p.installment_amount,
                    "principal_component":   p.principal_component,
                    "interest_component":    p.interest_component,
                    "kkdf_component":        p.kkdf_component,
                    "bsmv_component":        p.bsmv_component,
                    "installment_status":    p.installment_status,
                    "remaining_principal":   p.remaining_principal,
                    "remaining_interest":    p.remaining_interest,
                    "remaining_kkdf":        p.remaining_kkdf,
                    "remaining_bsmv":        p.remaining_bsmv,
                }))
                .collect::<Vec<_>>(),
        ),
        Err(e) => {
            tracing::error!("get_payment_schedule: {}", e);
            HttpResponse::InternalServerError()
                .json(serde_json::json!({ "error": "Query failed" }))
        }
    }
}
