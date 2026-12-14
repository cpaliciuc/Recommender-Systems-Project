"""Reset the test account to a brand-new listener, right before a demo.

    python backend/scripts/reset_demo_account.py

Signs in with TESTING_USER_EMAIL / TESTING_USER_PASSWORD from frontend/.env
to find the account's id, then deletes every row the app keeps for it
(profile, picks, taste, feedback, study answers). The account itself stays,
so the next sign-in starts at onboarding: the cold-start flow.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import httpx
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))
load_dotenv(PROJECT_ROOT / "frontend" / ".env", override=False)

from backend.app.config import settings  # noqa: E402
from backend.app.services import db  # noqa: E402
from backend.scripts.clear_listener import TABLES  # noqa: E402


def main() -> int:
    email = os.environ.get("TESTING_USER_EMAIL")
    password = os.environ.get("TESTING_USER_PASSWORD")
    url = os.environ.get("VITE_SUPABASE_URL")
    key = os.environ.get("VITE_SUPABASE_PUBLISHABLE_KEY")
    if not (email and password and url and key):
        print("Missing test credentials in frontend/.env")
        return 1
    if not settings.database_configured:
        print("No database connection configured in backend/.env")
        return 1

    response = httpx.post(
        f"{url}/auth/v1/token?grant_type=password",
        headers={"apikey": key},
        json={"email": email, "password": password},
        timeout=30,
    )
    if response.status_code != 200:
        print(f"Sign-in failed ({response.status_code}); check the test credentials.")
        return 1
    user_id = response.json()["user"]["id"]

    # Maintenance task on one known account: a service connection is fine here.
    with db.service_connection() as cursor:
        for table, column in TABLES:
            cursor.execute(f"delete from {table} where {column} = %s", (user_id,))
            print(f"  {table}: deleted {cursor.rowcount} row(s)")
    db.close_pool()
    print("The test account now starts at onboarding.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
