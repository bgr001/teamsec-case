// src/api/client.ts
// Typed API client for the Rust backend

const BASE = import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8080";

let _token: string | null = localStorage.getItem("jwt_token");

export function setToken(t: string | null) {
  _token = t;
  if (t) localStorage.setItem("jwt_token", t);
  else localStorage.removeItem("jwt_token");
}

export function getToken() {
  return _token;
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(options.headers as Record<string, string> ?? {}),
  };
  if (_token) headers["Authorization"] = `Bearer ${_token}`;

  const res = await fetch(`${BASE}${path}`, { ...options, headers });

  if (res.status === 401) {
    setToken(null);
    window.location.href = "/login";
  }

  if (!res.ok) {
    const err = await res.json().catch(() => ({ error: res.statusText }));
    throw new Error(err.error ?? "Request failed");
  }

  return res.json() as Promise<T>;
}

// ── Auth ──────────────────────────────────────────────────────

export interface LoginResponse {
  token: string;
  role: "admin" | "normaluser" | "guest";
  username: string;
}

export async function login(username: string, password: string): Promise<LoginResponse> {
  const resp = await request<LoginResponse>("/auth/login", {
    method: "POST",
    body: JSON.stringify({ username, password }),
  });
  setToken(resp.token);
  return resp;
}

export function logout() {
  setToken(null);
}

// ── Portfolio ─────────────────────────────────────────────────

export interface PortfolioSummary {
  total_loans: number;
  total_origination: number;
  total_outstanding: number;
  retail_loans: number;
  commercial_loans: number;
  delinquent_loans: number;
  delinquency_rate: number;
  avg_interest_rate_retail: number;
  avg_interest_rate_commercial: number;
}

export async function getPortfolioSummary(): Promise<PortfolioSummary> {
  return request<PortfolioSummary>("/api/portfolio/summary");
}

export interface Loan {
  loan_account_number: string;
  customer_id: string;
  customer_type: string;
  loan_status_code: string;
  days_past_due: number;
  loan_segment: "retail" | "commercial";
  original_loan_amount: number;
  outstanding_principal_balance: number;
  nominal_interest_rate: number;
  total_installment_count: number;
  paid_installment_count: number;
  loan_start_date: string;
  final_maturity_date: string;
}

export interface LoansResponse {
  page: number;
  page_size: number;
  data: Loan[];
}

export async function getLoans(
  segment?: "retail" | "commercial" | "all",
  page = 1,
  pageSize = 50
): Promise<LoansResponse> {
  const params = new URLSearchParams({
    page: String(page),
    page_size: String(pageSize),
    ...(segment && segment !== "all" ? { segment } : {}),
  });
  return request<LoansResponse>(`/api/portfolio/loans?${params}`);
}

export interface DelinquencyRow {
  bucket: string;
  loan_segment: string;
  loan_count: number;
  outstanding_balance: number;
}

export async function getDelinquency(): Promise<DelinquencyRow[]> {
  return request<DelinquencyRow[]>("/api/portfolio/delinquency");
}

export async function getLoanDetail(loanId: string): Promise<Loan & Record<string, unknown>> {
  return request(`/api/portfolio/loans/${loanId}`);
}

// ── Payments ──────────────────────────────────────────────────

export interface PaymentInstallment {
  loan_account_number: string;
  installment_number: number;
  scheduled_payment_date: string;
  actual_payment_date: string | null;
  installment_amount: number;
  principal_component: number;
  interest_component: number;
  kkdf_component: number;
  bsmv_component: number;
  installment_status: "A" | "K";
  remaining_principal: number;
}

export async function getPaymentSchedule(loanId: string): Promise<PaymentInstallment[]> {
  return request<PaymentInstallment[]>(`/api/payments/${loanId}`);
}

// ── Data Quality ──────────────────────────────────────────────

export interface DqIssue {
  check_name: string;
  segment: string;
  affected_count: number;
  total_count: number;
  pct_affected: number;
  severity: "high" | "medium" | "low" | "info";
  description: string;
}

export async function getDqReport(): Promise<DqIssue[]> {
  return request<DqIssue[]>("/api/dq/report");
}

// ── Admin ─────────────────────────────────────────────────────

export interface UserSummary {
  id: string;
  username: string;
  role: "admin" | "normaluser" | "guest";
  created_at: string;
}

export async function listUsers(): Promise<UserSummary[]> {
  return request<UserSummary[]>("/api/admin/users");
}

export async function createUser(
  username: string,
  password: string,
  role: UserSummary["role"]
): Promise<{ id: string }> {
  return request("/api/admin/users", {
    method: "POST",
    body: JSON.stringify({ username, password, role }),
  });
}

export async function deleteUser(id: string): Promise<void> {
  return request(`/api/admin/users/${id}`, { method: "DELETE" });
}
