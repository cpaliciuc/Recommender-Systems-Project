"""Delete everything the app stores for one listener.

Usage:
    .venv\\Scripts\\python.exe backend\\scripts\\clear_listener.py <user_id>

Uses a service connection (RLS bypassed) because the listener's own token
would only see their own rows anyway, and this has to work for a user id
that is not signed in.
"""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.config import settings  # noqa: E402

from backend.app.services import db  # noqa: E402

TABLES = [
    ("public.feedback", "user_id"),
    ("public.evaluations", "user_id"),
    ("public.taste_profiles", "user_id"),
    ("public.sessions", "user_id"),
    ("public.profiles", "id"),
]


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 1

    user_id = sys.argv[1].strip()
    if not user_id:
        print("Give a user id.")
        return 1

    if not settings.database_configured:
        print("No database connection configured in backend/.env")
        return 1

    with db.service_connection() as cursor:
        cursor.execute("select id, email from auth.users where id = %s", (user_id,))
        account = cursor.fetchone()
        if account:
            print(f"account: {account.get('email')} ({account.get('id')})")
        else:
            print(f"no auth.users row for {user_id} (clearing app rows anyway)")

        for table, key in TABLES:
            cursor.execute(f"delete from {table} where {key} = %s", (user_id,))
            print(f"  {table}: deleted {cursor.rowcount} row(s)")

    print("Done.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
