use actix_cors::Cors;
use actix_web::{middleware::Logger, web, App, HttpServer};
use std::env;
use tracing_subscriber::{layer::SubscriberExt, util::SubscriberInitExt};
use utoipa::OpenApi;
use utoipa_swagger_ui::SwaggerUi;

mod db;
mod handlers;
mod middleware;
mod models;

pub struct AppState {
    pub db: sqlx::PgPool,
    pub jwt_secret: String,
}

#[derive(OpenApi)]
#[openapi(
    info(title = "Loan Portfolio Analytics API", version = "1.0.0",
         description = "REST API for the Loan Portfolio Data Warehouse Platform. \
                        All /api/* routes require Bearer JWT. Get token via POST /auth/login."),
    paths(
        handlers::health::health_check,
        handlers::auth::login,
        handlers::portfolio::get_summary,
        handlers::portfolio::get_loans,
        handlers::portfolio::get_delinquency,
        handlers::portfolio::get_loan_detail,
        handlers::payments::get_payment_schedule,
        handlers::dq::get_dq_report,
        handlers::admin::list_users,
        handlers::admin::create_user,
        handlers::admin::update_user,
        handlers::admin::delete_user,
        handlers::admin::get_system_status,
        handlers::admin::resolve_dq_issue,
    ),
    components(schemas(models::LoginRequest, models::LoginResponse, models::UserRole, models::CreateUserRequest)),
    tags(
        (name = "auth",      description = "Authentication"),
        (name = "portfolio", description = "Loan portfolio analytics"),
        (name = "payments",  description = "Payment schedules"),
        (name = "dq",        description = "Data quality"),
        (name = "admin",     description = "User management (Admin only)"),
        (name = "health",    description = "Service health"),
    ),
    modifiers(&SecurityAddon),
)]
struct ApiDoc;

struct SecurityAddon;
impl utoipa::Modify for SecurityAddon {
    fn modify(&self, openapi: &mut utoipa::openapi::OpenApi) {
        if let Some(c) = openapi.components.as_mut() {
            c.add_security_scheme("bearer_auth",
                utoipa::openapi::security::SecurityScheme::Http(
                    utoipa::openapi::security::HttpBuilder::new()
                        .scheme(utoipa::openapi::security::HttpAuthScheme::Bearer)
                        .bearer_format("JWT").build()));
        }
    }
}

#[actix_web::main]
async fn main() -> std::io::Result<()> {
    dotenv::dotenv().ok();
    tracing_subscriber::registry()
        .with(tracing_subscriber::EnvFilter::new(
            env::var("RUST_LOG").unwrap_or_else(|_| "info".into())))
        .with(tracing_subscriber::fmt::layer())
        .init();

    let database_url = env::var("DATABASE_URL").expect("DATABASE_URL must be set");
    let jwt_secret   = env::var("JWT_SECRET").expect("JWT_SECRET must be set");
    let bind_addr    = env::var("BIND_ADDR").unwrap_or_else(|_| "0.0.0.0:8080".into());

    let pool = db::init_pool(&database_url).await.expect("DB connection failed");
    sqlx::migrate!("./migrations").run(&pool).await.expect("Migration failed");

    tracing::info!("Server: {}  |  Swagger: http://{}/swagger-ui/", bind_addr, bind_addr);

    let openapi = ApiDoc::openapi();
    let state   = web::Data::new(AppState { db: pool, jwt_secret });

    HttpServer::new(move || {
        App::new()
            .app_data(state.clone())
            .wrap(Cors::default().allow_any_origin().allow_any_method().allow_any_header().max_age(3600))
            .wrap(Logger::default())
            .service(SwaggerUi::new("/swagger-ui/{_:.*}").url("/api-docs/openapi.json", openapi.clone()))
            .route("/health",     web::get().to(handlers::health::health_check))
            .route("/auth/login", web::post().to(handlers::auth::login))
            .service(
                web::scope("/api")
                    .wrap(middleware::auth::JwtMiddleware)
                    .route("/portfolio/summary",         web::get().to(handlers::portfolio::get_summary))
                    .route("/portfolio/loans",           web::get().to(handlers::portfolio::get_loans))
                    .route("/portfolio/delinquency",     web::get().to(handlers::portfolio::get_delinquency))
                    .route("/portfolio/loans/{loan_id}", web::get().to(handlers::portfolio::get_loan_detail))
                    .route("/payments/{loan_id}",        web::get().to(handlers::payments::get_payment_schedule))
                    .route("/dq/report",                 web::get().to(handlers::dq::get_dq_report))
                    .service(
                        web::scope("/admin")
                            .wrap(middleware::auth::AdminOnly)
                            .route("/users",              web::get().to(handlers::admin::list_users))
                            .route("/users",              web::post().to(handlers::admin::create_user))
                            .route("/users/{id}",         web::put().to(handlers::admin::update_user))
                            .route("/users/{id}",         web::delete().to(handlers::admin::delete_user))
                            .route("/system",             web::get().to(handlers::admin::get_system_status))
                            .route("/dq/{id}/resolve",    web::put().to(handlers::admin::resolve_dq_issue)),
                    ),
            )
    })
    .bind(&bind_addr)?
    .run()
    .await
}
