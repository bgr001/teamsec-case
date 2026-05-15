use chrono::{DateTime, Utc};
use serde::{Deserialize, Serialize};
use sqlx::FromRow;
use uuid::Uuid;
use utoipa::ToSchema;

// ── User / Auth ───────────────────────────────────────────────────────────────

#[derive(Debug, Serialize, Deserialize, Clone, PartialEq, sqlx::Type, ToSchema)]
#[sqlx(type_name = "user_role", rename_all = "lowercase")]
#[serde(rename_all = "lowercase")]
pub enum UserRole {
    Admin,
    Normaluser,
    Guest,
}

impl std::fmt::Display for UserRole {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            UserRole::Admin      => write!(f, "admin"),
            UserRole::Normaluser => write!(f, "normaluser"),
            UserRole::Guest      => write!(f, "guest"),
        }
    }
}

#[derive(Debug, Deserialize, validator::Validate, ToSchema)]
pub struct LoginRequest {
    /// Username (min 3 characters)
    #[validate(length(min = 3))]
    pub username: String,
    /// Password (min 6 characters)
    #[validate(length(min = 6))]
    pub password: String,
}

#[derive(Debug, Serialize, ToSchema)]
pub struct LoginResponse {
    /// Signed JWT token — use as `Authorization: Bearer <token>`
    pub token:    String,
    pub role:     String,
    pub username: String,
}

#[derive(Debug, Serialize, Deserialize, Clone)]
pub struct Claims {
    pub sub:       String,   // user UUID
    pub username:  String,
    pub role:      String,
    pub tenant_id: String,
    pub exp:       usize,
}

#[derive(Debug, FromRow)]
pub struct UserRow {
    pub id:            Uuid,
    pub username:      String,
    pub password_hash: String,
    pub role:          String,
    pub tenant_id:     Uuid,
}

// ── Admin ─────────────────────────────────────────────────────────────────────

#[derive(Debug, Deserialize, validator::Validate, ToSchema)]
pub struct CreateUserRequest {
    /// Username (3–64 characters)
    #[validate(length(min = 3, max = 64))]
    pub username: String,
    /// Password (min 8 characters)
    #[validate(length(min = 8))]
    pub password: String,
    /// Role to assign
    pub role: UserRole,
}

#[derive(Debug, Serialize, FromRow, ToSchema)]
pub struct UserSummary {
    pub id:         Uuid,
    pub username:   String,
    pub role:       String,
    pub created_at: DateTime<Utc>,
}

// ── Data Quality ──────────────────────────────────────────────────────────────

#[derive(Debug, Serialize, FromRow, ToSchema)]
pub struct DqIssue {
    pub check_name:     String,
    pub segment:        String,
    pub affected_count: i64,
    pub total_count:    i64,
    pub pct_affected:   f64,
    pub severity:       String,
    pub description:    String,
}
