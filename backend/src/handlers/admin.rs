use crate::{models::{Claims, CreateUserRequest, UserSummary}, AppState};
use actix_web::{web, HttpRequest, HttpResponse};
use uuid::Uuid;
use validator::Validate;

fn require_admin(req: &HttpRequest) -> Option<HttpResponse> {
    let role = req.extensions().get::<Claims>().map(|c| c.role.clone()).unwrap_or_default();
    if role != "admin" {
        Some(HttpResponse::Forbidden().json(serde_json::json!({ "error": "Admin role required" })))
    } else {
        None
    }
}

/// List all users. Admin only.
#[utoipa::path(get, path = "/api/admin/users", tag = "admin",
    security(("bearer_auth" = [])),
    responses((status=200,description="List of users"),(status=403,description="Forbidden")))]
pub async fn list_users(req: HttpRequest, state: web::Data<AppState>) -> HttpResponse {
    if let Some(e) = require_admin(&req) { return e; }
    match sqlx::query_as!(UserSummary,
        r#"SELECT id, username, role::text AS "role!", created_at FROM users ORDER BY created_at DESC"#)
        .fetch_all(&state.db).await
    {
        Ok(r)  => HttpResponse::Ok().json(r),
        Err(e) => { tracing::error!("list_users: {}", e);
            HttpResponse::InternalServerError().json(serde_json::json!({"error":"Query failed"})) }
    }
}

/// Create a new user. Admin only.
#[utoipa::path(post, path = "/api/admin/users", tag = "admin",
    security(("bearer_auth" = [])), request_body = CreateUserRequest,
    responses((status=201,description="Created"),(status=409,description="Username taken")))]
pub async fn create_user(req: HttpRequest, state: web::Data<AppState>,
    body: web::Json<CreateUserRequest>) -> HttpResponse
{
    if let Some(e) = require_admin(&req) { return e; }
    if let Err(e) = body.validate() {
        return HttpResponse::BadRequest().json(serde_json::json!({"error": e.to_string()}));
    }
    let hash = match bcrypt::hash(&body.password, 12) {
        Ok(h) => h,
        Err(_) => return HttpResponse::InternalServerError().finish(),
    };
    let role_str = body.role.to_string();
    match sqlx::query!(
        r#"INSERT INTO users (id, username, password_hash, role, tenant_id)
           VALUES ($1,$2,$3,$4::user_role,$5) RETURNING id"#,
        Uuid::new_v4(), body.username, hash, role_str, Uuid::new_v4())
        .fetch_one(&state.db).await
    {
        Ok(r) => HttpResponse::Created().json(serde_json::json!({"id": r.id})),
        Err(e) if e.to_string().contains("unique") || e.to_string().contains("duplicate") =>
            HttpResponse::Conflict().json(serde_json::json!({"error":"Username already exists"})),
        Err(e) => { tracing::error!("create_user: {}", e);
            HttpResponse::InternalServerError().json(serde_json::json!({"error":"Query failed"})) }
    }
}

/// Update a user's role. Admin only.
#[utoipa::path(put, path = "/api/admin/users/{id}", tag = "admin",
    security(("bearer_auth" = [])),
    params(("id" = Uuid, Path, description = "User UUID")),
    responses((status=200,description="Updated"),(status=400,description="Bad role"),
              (status=404,description="Not found")))]
pub async fn update_user(req: HttpRequest, state: web::Data<AppState>,
    path: web::Path<Uuid>, body: web::Json<serde_json::Value>) -> HttpResponse
{
    if let Some(e) = require_admin(&req) { return e; }
    let id = path.into_inner();
    let valid_roles = ["admin", "normaluser", "guest"];
    let role = match body.get("role").and_then(|r| r.as_str()) {
        Some(r) if valid_roles.contains(&r) => r.to_string(),
        Some(r) => return HttpResponse::BadRequest().json(serde_json::json!({
            "error": format!("Invalid role '{}'. Valid: admin | normaluser | guest", r)})),
        None => return HttpResponse::BadRequest()
            .json(serde_json::json!({"error":"Missing 'role' field"})),
    };
    match sqlx::query!(
        "UPDATE users SET role=$1::user_role, updated_at=NOW() WHERE id=$2 RETURNING id",
        role, id).fetch_optional(&state.db).await
    {
        Ok(Some(_)) => HttpResponse::Ok().json(serde_json::json!({"updated": id})),
        Ok(None)    => HttpResponse::NotFound().json(serde_json::json!({"error":"User not found"})),
        Err(e) => { tracing::error!("update_user: {}", e);
            HttpResponse::InternalServerError().json(serde_json::json!({"error":"Query failed"})) }
    }
}

/// Delete a user. Admin only.
#[utoipa::path(delete, path = "/api/admin/users/{id}", tag = "admin",
    security(("bearer_auth" = [])),
    params(("id" = Uuid, Path, description = "User UUID")),
    responses((status=204,description="Deleted"),(status=404,description="Not found")))]
pub async fn delete_user(req: HttpRequest, state: web::Data<AppState>,
    path: web::Path<Uuid>) -> HttpResponse
{
    if let Some(e) = require_admin(&req) { return e; }
    let id = path.into_inner();
    match sqlx::query!("DELETE FROM users WHERE id=$1 RETURNING id", id)
        .fetch_optional(&state.db).await
    {
        Ok(Some(_)) => HttpResponse::NoContent().finish(),
        Ok(None)    => HttpResponse::NotFound().json(serde_json::json!({"error":"User not found"})),
        Err(e) => { tracing::error!("delete_user: {}", e);
            HttpResponse::InternalServerError().json(serde_json::json!({"error":"Query failed"})) }
    }
}

// ── System configuration (Admin) ──────────────────────────────────────────────

/// System status: DB stats, DQ summary, last ETL run. Admin only.
#[utoipa::path(get, path = "/api/admin/system", tag = "admin",
    security(("bearer_auth" = [])),
    responses((status=200,description="System status"),(status=403,description="Forbidden")))]
pub async fn get_system_status(req: HttpRequest, state: web::Data<AppState>) -> HttpResponse {
    if let Some(e) = require_admin(&req) { return e; }

    let lc = sqlx::query!(r#"
        SELECT COUNT(*)                                          AS "total!",
               COUNT(*) FILTER (WHERE loan_segment='retail')    AS "retail!",
               COUNT(*) FILTER (WHERE loan_segment='commercial')AS "commercial!",
               MAX(loaded_at)                                   AS last_loaded
        FROM loans"#).fetch_one(&state.db).await;

    let dq = sqlx::query!(r#"
        SELECT COUNT(*) FILTER (WHERE severity='high'   AND NOT resolved) AS "high_open!",
               COUNT(*) FILTER (WHERE severity='medium' AND NOT resolved) AS "medium_open!",
               MAX(run_date) AS last_dq_run
        FROM dq_checks"#).fetch_one(&state.db).await;

    let snap = sqlx::query!(
        "SELECT MAX(snapshot_date) AS last_snapshot FROM portfolio_snapshots")
        .fetch_one(&state.db).await;

    match (lc, dq, snap) {
        (Ok(lc), Ok(dq), Ok(sd)) => HttpResponse::Ok().json(serde_json::json!({
            "database":      { "total_loans": lc.total, "retail_loans": lc.retail,
                               "commercial_loans": lc.commercial, "last_etl_load": lc.last_loaded },
            "data_quality":  { "open_high_issues": dq.high_open, "open_medium_issues": dq.medium_open,
                               "last_dq_run": dq.last_dq_run },
            "snapshots":     { "last_snapshot_date": sd.last_snapshot },
            "services":      { "api": "healthy", "swagger_ui": "/swagger-ui/" }
        })),
        _ => HttpResponse::InternalServerError()
            .json(serde_json::json!({"error":"Status query failed"})),
    }
}

/// Mark a DQ issue as resolved. Admin only.
#[utoipa::path(put, path = "/api/admin/dq/{id}/resolve", tag = "admin",
    security(("bearer_auth" = [])),
    params(("id" = i64, Path, description = "DQ check row ID")),
    responses((status=200,description="Resolved"),(status=404,description="Not found")))]
pub async fn resolve_dq_issue(req: HttpRequest, state: web::Data<AppState>,
    path: web::Path<i64>) -> HttpResponse
{
    if let Some(e) = require_admin(&req) { return e; }
    let id = path.into_inner();
    match sqlx::query!("UPDATE dq_checks SET resolved=TRUE WHERE id=$1 RETURNING id", id)
        .fetch_optional(&state.db).await
    {
        Ok(Some(_)) => HttpResponse::Ok().json(serde_json::json!({"resolved": id})),
        Ok(None)    => HttpResponse::NotFound().json(serde_json::json!({"error":"DQ issue not found"})),
        Err(e) => { tracing::error!("resolve_dq: {}", e);
            HttpResponse::InternalServerError().json(serde_json::json!({"error":"Query failed"})) }
    }
}
