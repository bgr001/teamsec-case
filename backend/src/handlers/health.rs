use actix_web::HttpResponse;

/// Service health check — no authentication required.
#[utoipa::path(
    get, path = "/health",
    tag = "health",
    responses(
        (status = 200, description = "Service is healthy"),
    )
)]
pub async fn health_check() -> HttpResponse {
    HttpResponse::Ok().json(serde_json::json!({
        "status":  "ok",
        "service": "loan-platform-backend",
        "version": env!("CARGO_PKG_VERSION"),
    }))
}
