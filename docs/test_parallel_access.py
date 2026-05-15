#!/usr/bin/env python3
"""
test_parallel_access.py
=======================
Demonstrates multi-tenant parallel access with all three user roles.
Run this after `docker compose up -d` and the ETL pipeline has loaded data.

Usage:
    python3 docs/test_parallel_access.py

Requirements:
    pip install requests
"""

import concurrent.futures
import json
import sys
import time
from dataclasses import dataclass

import requests

BASE = "http://localhost:8080"

USERS = [
    {"username": "admin",   "password": "Admin@1234",   "expected_role": "admin"},
    {"username": "analyst", "password": "Analyst@1234", "expected_role": "normaluser"},
    {"username": "auditor", "password": "Auditor@1234", "expected_role": "guest"},
]


@dataclass
class TestResult:
    user: str
    role: str
    test: str
    status: int
    passed: bool
    detail: str


def login(username: str, password: str) -> str:
    """Authenticate and return JWT token."""
    resp = requests.post(
        f"{BASE}/auth/login",
        json={"username": username, "password": password},
        timeout=10,
    )
    resp.raise_for_status()
    return resp.json()["token"]


def run_tests_for_user(user: dict) -> list[TestResult]:
    """Run all role-appropriate tests for one user."""
    results = []
    username = user["username"]
    role     = user["expected_role"]

    try:
        token = login(username, user["password"])
    except Exception as e:
        results.append(TestResult(username, role, "login", 0, False, str(e)))
        return results

    headers = {"Authorization": f"Bearer {token}"}

    def test(name: str, method: str, path: str, expect_status: int, body=None) -> TestResult:
        try:
            fn = getattr(requests, method)
            kwargs = {"headers": headers, "timeout": 10}
            if body:
                kwargs["json"] = body
            resp = fn(f"{BASE}{path}", **kwargs)
            passed = resp.status_code == expect_status
            detail = f"HTTP {resp.status_code}"
            if not passed:
                detail += f" (expected {expect_status}) — {resp.text[:120]}"
            return TestResult(username, role, name, resp.status_code, passed, detail)
        except Exception as e:
            return TestResult(username, role, name, 0, False, str(e))

    # ── Tests all users share ──────────────────────────────────
    results.append(test("GET /health",             "get", "/health",                      200))
    results.append(test("GET /api/portfolio/summary", "get", "/api/portfolio/summary",    200))
    results.append(test("GET /api/portfolio/delinquency","get","/api/portfolio/delinquency",200))

    # ── Tests NormalUser and Admin can do ─────────────────────
    if role in ("admin", "normaluser"):
        results.append(test("GET /api/portfolio/loans",  "get", "/api/portfolio/loans",   200))
        results.append(test("GET /api/payments (retail)", "get",
                            "/api/payments/LN-RETAIL-00001", 200))

    # ── Tests Guest should be blocked from ────────────────────
    if role == "guest":
        results.append(test("GET /api/portfolio/loans (guest→403)", "get",
                            "/api/portfolio/loans", 403))
        results.append(test("GET /api/dq/report (guest→403)", "get",
                            "/api/dq/report", 403))

    # ── Admin-only tests ──────────────────────────────────────
    if role == "admin":
        results.append(test("GET /api/dq/report",       "get",  "/api/dq/report",         200))
        results.append(test("GET /api/admin/users",     "get",  "/api/admin/users",        200))
        results.append(test("GET /api/admin/system",    "get",  "/api/admin/system",       200))
        # Non-admin should be blocked
        results.append(test("POST /api/admin/users (valid)", "post", "/api/admin/users",
                            201, {"username": f"testuser_{int(time.time())}",
                                  "password": "TestPass@1", "role": "guest"}))

    # ── Non-admin should be blocked from admin routes ─────────
    if role in ("normaluser", "guest"):
        results.append(test("GET /api/admin/users (→403)", "get",  "/api/admin/users", 403))
        results.append(test("GET /api/admin/system (→403)", "get", "/api/admin/system", 403))

    return results


def main():
    print("=" * 60)
    print("  Multi-Tenant Parallel Access Test")
    print(f"  Target: {BASE}")
    print("=" * 60)

    # Check API is reachable
    try:
        requests.get(f"{BASE}/health", timeout=5).raise_for_status()
    except Exception as e:
        print(f"\n❌  Cannot reach {BASE}/health: {e}")
        print("   Make sure the stack is running: docker compose up -d")
        sys.exit(1)

    print("\nRunning tests for 3 users in parallel...\n")
    t0 = time.time()

    all_results: list[TestResult] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        futures = {pool.submit(run_tests_for_user, u): u for u in USERS}
        for fut in concurrent.futures.as_completed(futures):
            all_results.extend(fut.result())

    elapsed = time.time() - t0

    # Print results grouped by user
    for username in [u["username"] for u in USERS]:
        user_results = [r for r in all_results if r.user == username]
        role = user_results[0].role if user_results else "?"
        print(f"  [{username}]  role={role}")
        for r in user_results:
            icon = "✓" if r.passed else "✗"
            print(f"    {icon}  {r.test:45s}  {r.detail}")
        print()

    passed = sum(1 for r in all_results if r.passed)
    failed = sum(1 for r in all_results if not r.passed)
    total  = len(all_results)

    print("=" * 60)
    print(f"  PASSED : {passed}/{total}")
    print(f"  FAILED : {failed}/{total}")
    print(f"  TIME   : {elapsed:.2f}s  (all 3 users ran concurrently)")
    print("=" * 60)

    if failed:
        print("\nFailed tests:")
        for r in all_results:
            if not r.passed:
                print(f"  [{r.user}] {r.test}: {r.detail}")
        sys.exit(1)
    else:
        print("\nAll tests passed ✓")


if __name__ == "__main__":
    main()
