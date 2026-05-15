use crate::models::Claims;
use actix_web::{
    body::EitherBody,
    dev::{forward_ready, Service, ServiceRequest, ServiceResponse, Transform},
    Error, HttpResponse,
};
use futures::future::{ok, LocalBoxFuture, Ready};
use jsonwebtoken::{decode, DecodingKey, Validation};
use std::{env, rc::Rc};

// ── JWT Middleware ────────────────────────────────────────────────────────────

pub struct JwtMiddleware;

impl<S, B> Transform<S, ServiceRequest> for JwtMiddleware
where
    S: Service<ServiceRequest, Response = ServiceResponse<B>, Error = Error> + 'static,
    B: 'static,
{
    type Response = ServiceResponse<EitherBody<B>>;
    type Error = Error;
    type Transform = JwtMiddlewareService<S>;
    type InitError = ();
    type Future = Ready<Result<Self::Transform, Self::InitError>>;

    fn new_transform(&self, service: S) -> Self::Future {
        ok(JwtMiddlewareService { service: Rc::new(service) })
    }
}

pub struct JwtMiddlewareService<S> {
    service: Rc<S>,
}

impl<S, B> Service<ServiceRequest> for JwtMiddlewareService<S>
where
    S: Service<ServiceRequest, Response = ServiceResponse<B>, Error = Error> + 'static,
    B: 'static,
{
    type Response = ServiceResponse<EitherBody<B>>;
    type Error = Error;
    type Future = LocalBoxFuture<'static, Result<Self::Response, Self::Error>>;

    forward_ready!(service);

    fn call(&self, req: ServiceRequest) -> Self::Future {
        let service = Rc::clone(&self.service);

        Box::pin(async move {
            let token = req
                .headers()
                .get("Authorization")
                .and_then(|h| h.to_str().ok())
                .and_then(|s| s.strip_prefix("Bearer "));

            let jwt_secret = env::var("JWT_SECRET").unwrap_or_default();
            let claims = token.and_then(|t| {
                decode::<Claims>(
                    t,
                    &DecodingKey::from_secret(jwt_secret.as_bytes()),
                    &Validation::default(),
                )
                .ok()
                .map(|d| d.claims)
            });

            match claims {
                Some(c) => {
                    req.extensions_mut().insert(c);
                    service.call(req).await.map(|r| r.map_into_left_body())
                }
                None => {
                    let resp = HttpResponse::Unauthorized()
                        .json(serde_json::json!({ "error": "Invalid or missing token" }));
                    Ok(req.into_response(resp).map_into_right_body())
                }
            }
        })
    }
}

// ── Admin-Only Middleware ─────────────────────────────────────────────────────

pub struct AdminOnly;

impl<S, B> Transform<S, ServiceRequest> for AdminOnly
where
    S: Service<ServiceRequest, Response = ServiceResponse<B>, Error = Error> + 'static,
    B: 'static,
{
    type Response = ServiceResponse<EitherBody<B>>;
    type Error = Error;
    type Transform = AdminOnlyService<S>;
    type InitError = ();
    type Future = Ready<Result<Self::Transform, Self::InitError>>;

    fn new_transform(&self, service: S) -> Self::Future {
        ok(AdminOnlyService { service: Rc::new(service) })
    }
}

pub struct AdminOnlyService<S> {
    service: Rc<S>,
}

impl<S, B> Service<ServiceRequest> for AdminOnlyService<S>
where
    S: Service<ServiceRequest, Response = ServiceResponse<B>, Error = Error> + 'static,
    B: 'static,
{
    type Response = ServiceResponse<EitherBody<B>>;
    type Error = Error;
    type Future = LocalBoxFuture<'static, Result<Self::Response, Self::Error>>;

    forward_ready!(service);

    fn call(&self, req: ServiceRequest) -> Self::Future {
        let service = Rc::clone(&self.service);
        Box::pin(async move {
            let is_admin = req
                .extensions()
                .get::<Claims>()
                .map(|c| c.role == "admin")
                .unwrap_or(false);

            if is_admin {
                service.call(req).await.map(|r| r.map_into_left_body())
            } else {
                let resp = HttpResponse::Forbidden()
                    .json(serde_json::json!({ "error": "Admin access required" }));
                Ok(req.into_response(resp).map_into_right_body())
            }
        })
    }
}
