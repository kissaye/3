"""
Minimal smoke test for key backend APIs.

Usage:
  python src/smoke_check.py --base-url http://127.0.0.1:8000
  python src/smoke_check.py --base-url http://127.0.0.1:8000 --api-key DEMO_AUDITOR_KEY --with-write
"""
from __future__ import annotations

import argparse
import sys
from typing import Any

import requests


def _req(method: str, base_url: str, path: str, headers: dict[str, str], json_body: dict[str, Any] | None = None) -> tuple[bool, str]:
    url = base_url.rstrip("/") + path
    try:
        resp = requests.request(method, url, headers=headers, json=json_body, timeout=40)
    except Exception as e:
        return False, f"{method} {path} -> EXCEPTION: {e}"

    if resp.status_code >= 400:
        body = resp.text[:300].replace("\n", " ")
        return False, f"{method} {path} -> {resp.status_code} {body}"
    return True, f"{method} {path} -> {resp.status_code}"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="http://127.0.0.1:8000")
    ap.add_argument("--api-key", default="")
    ap.add_argument("--role", default="")
    ap.add_argument("--user-id", default="")
    ap.add_argument("--dept-id", default="")
    ap.add_argument("--with-write", action="store_true")
    args = ap.parse_args()

    headers: dict[str, str] = {}
    if args.api_key:
        headers["x-api-key"] = args.api_key
    if args.role:
        headers["x-role"] = args.role
    if args.user_id:
        headers["x-user-id"] = args.user_id
    if args.dept_id:
        headers["x-dept-id"] = args.dept_id

    checks: list[tuple[str, str, dict[str, Any] | None]] = [
        ("GET", "/api/health", None),
        ("GET", "/api/auth/whoami", None),
        ("GET", "/api/projects?limit=1", None),
        ("GET", "/api/demo/closure", None),
        ("GET", "/api/twin/scenario", None),
        ("GET", "/api/evidence/verify", None),
    ]
    if args.with_write:
        checks.append(("POST", "/api/analysis/run", {}))

    ok_all = True
    for method, path, body in checks:
        ok, msg = _req(method, args.base_url, path, headers=headers, json_body=body)
        print(msg)
        if not ok:
            ok_all = False

    return 0 if ok_all else 1


if __name__ == "__main__":
    sys.exit(main())

