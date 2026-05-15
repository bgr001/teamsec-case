use crate::{models::{Claims, LoginRequest, LoginResponse, UserRow}, AppState};
use actix_web::{web, HttpResponse};
use chrono::Utc;
use jsonwebtoken::{encode, EncodingKey, Header};
use validator::Validate;

/// Authenticate and receive a JWT token.
#[utoipa::path(
    post, path = "/auth/login",
    tag = "auth",
    request_body = LoginRequest,
    responses(
        (status = 200, description = "JWT token issued",       body = LoginResponse),
        (status = 400, description = "Validation error"),
        (status = 401, description = "Invalid credentials"),
    )
)]
pub async fn login(
    state: web::Data<AppState>,
    body: web::Json<LoginRequest>,
) -> HttpResponse {
    if let Err(e) = body.validate() {
        return HttpResponse::BadRequest().json(serde_json::json!({ "error": e.to_string() }));
    }

    let row = sqlx::query_as!(
        UserRow,
        r#"SELECT id, username, password_hash, role::text AS "role!", tenant_id
           FROM users WHERE username = $1"#,
        body.username
    )
    .fetch_optional(&state.db)
    .await;

    let user = match row {
        Ok(Some(u)) => u,
        Ok(None) => {
            return HttpResponse::Unauthorized()
                .json(serde_json::json!({ "error": "Invalid credentials" }))
        }
        Err(e) => {
            tracing::error!("login DB error: {}", e);
            return HttpResponse::InternalServerError()
                .json(serde_json::json!({ "error": "Internal error" }));
        }
    };

    match bcrypt::verify(&body.password, &user.password_hash) {
        Ok(true) => {}
        _ => {
            return HttpResponse::Unauthorized()
                .json(serde_json::json!({ "error": "Invalid credentials" }))
        }
    }

    let exp = (Utc::now() + chrono::Duration::hours(24)).timestamp() as usize;
    let claims = Claims {
        sub:       user.id.to_string(),
        username:  user.username.clone(),
        role:      user.role.clone(),
        tenant_id: user.tenant_id.to_string(),
        exp,
    };

    match encode(
        &Header::default(),
        &claims,
        &EncodingKey::from_secret(state.jwt_secret.as_bytes()),
    ) {
        Ok(token) => HttpResponse::Ok().json(LoginResponse {
            token,
            role:     user.role,
            username: user.username,
        }),
        Err(e) => {
            tracing::error!("token encode error: {}", e);
            HttpResponse::InternalServerError()
                .json(serde_json::json!({ "error": "Token generation failed" }))
        }
    }
}
