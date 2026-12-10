"""Diagnostic: does the backend accept a real Supabase access token?"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import httpx
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

load_dotenv(PROJECT_ROOT / "frontend" / ".env", override=False)

API = os.environ.get("API_BASE", "http://127.0.0.1:8000")


def main() -> int:
    from backend.app.services.auth import decode_token, listener_from_request

    response = httpx.post(
        f"{os.environ['VITE_SUPABASE_URL']}/auth/v1/token?grant_type=password",
        headers={
            "apikey": os.environ["VITE_SUPABASE_PUBLISHABLE_KEY"],
            "Content-Type": "application/json",
        },
        json={
            "email": os.environ["TESTING_USER_EMAIL"],
            "password": os.environ["TESTING_USER_PASSWORD"],
        },
        timeout=30,
    )
    response.raise_for_status()
    token = response.json()["access_token"]

    print("--- local verification (no network) ---")
    claims = decode_token(token)
    print(f"  sub: {claims['sub']}")
    print(f"  role: {claims.get('role')}")
    print(f"  exp: {claims.get('exp')}")

    print("\n--- request against the running backend ---")
    with httpx.Client(timeout=60) as client:
        r = client.get(
            f"{API}/api/session/state", headers={"Authorization": f"Bearer {token}"}
        )
        print(f"  GET /api/session/state -> {r.status_code}")
        print(f"  body: {r.text[:200]}")

        r = client.get(f"{API}/api/session/state")
        print(f"  GET /api/session/state (no token) -> {r.status_code}")
        print(f"  body: {r.text[:200]}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
