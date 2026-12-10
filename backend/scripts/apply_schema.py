"""Apply the Supabase schema and migrations to a project.

Reads the connection details from backend/.env:

  DATABASE_URL            direct Postgres connection (preferred)
  SUPABASE_ACCESS_TOKEN + SUPABASE_PROJECT_REF   Management API fallback

Every statement is idempotent, so it is safe to run repeatedly.

Usage:
    .venv\\Scripts\\python.exe backend\\scripts\\apply_schema.py
    .venv\\Scripts\\python.exe backend\\scripts\\apply_schema.py --check
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import quote

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SUPABASE_DIR = PROJECT_ROOT / "supabase"
ENV_FILE = PROJECT_ROOT / "backend" / ".env"


def load_env() -> None:
    if ENV_FILE.exists():
        load_dotenv(ENV_FILE)
    else:
        load_dotenv()


def schema_files() -> list[Path]:
    """Schema first, then every migration in date order."""
    schema = SUPABASE_DIR / "schema.sql"
    files = [schema] if schema.exists() else []
    migrations = sorted((SUPABASE_DIR / "migrations").glob("*.sql"))
    return files + migrations


def connection_string() -> str | None:
    """Build a Postgres connection string from .env.

    Accepts either a full DATABASE_URL or the discrete libpq variables
    (host, port, database, user, password).
    """
    url = os.environ.get("DATABASE_URL")
    if url:
        return url

    host = os.environ.get("host")
    password = os.environ.get("password")
    if not host or not password:
        return None

    port = os.environ.get("port", "5432")
    database = os.environ.get("database", "postgres")
    user = os.environ.get("user", "postgres")
    return f"postgresql://{user}:{quote(password)}@{host}:{port}/{database}"


def apply_via_postgres(statements: list[str]) -> None:
    try:
        import psycopg
    except ImportError:
        sys.exit(
            "psycopg is required for direct connections:\n"
            "  .venv\\Scripts\\python.exe -m pip install \"psycopg[binary]\""
        )

    database_url = connection_string()
    if not database_url:
        sys.exit(
            "No database connection found. Set DATABASE_URL (or host, port, "
            "database, user, password) in backend/.env"
        )

    with psycopg.connect(database_url, autocommit=True) as connection:
        with connection.cursor() as cursor:
            for statement in statements:
                cursor.execute(statement)


def apply_via_management_api(statements: list[str]) -> None:
    token = os.environ.get("SUPABASE_ACCESS_TOKEN")
    project_ref = os.environ.get("SUPABASE_PROJECT_REF")
    if not token or not project_ref:
        sys.exit(
            "Set DATABASE_URL, or SUPABASE_ACCESS_TOKEN + SUPABASE_PROJECT_REF, "
            "in backend/.env"
        )

    for statement in statements:
        payload = json.dumps({"query": statement}).encode()
        request = urllib.request.Request(
            f"https://api.supabase.com/v1/projects/{project_ref}/database/query",
            data=payload,
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                response.read()
        except urllib.error.HTTPError as error:
            detail = error.read().decode(errors="replace")
            sys.exit(f"Management API error {error.code}:\n{detail}")


def split_statements(sql: str) -> list[str]:
    """Split a SQL file into executable statements.

    Dollar-quoted function bodies ($$ ... $$) are kept intact.
    """
    statements: list[str] = []
    current: list[str] = []
    in_dollar = False
    for line in sql.splitlines():
        if "$$" in line:
            # Toggle on an odd number of $$ occurrences (start or end of body)
            if line.count("$$") % 2 == 1:
                in_dollar = not in_dollar
        current.append(line)
        if not in_dollar and line.rstrip().endswith(";"):
            statement = "\n".join(current).strip()
            if statement.strip(";").strip():
                statements.append(statement)
            current = []
    tail = "\n".join(current).strip()
    if tail:
        statements.append(tail)
    return statements


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="print the files that would be applied and exit",
    )
    args = parser.parse_args()

    load_env()

    files = schema_files()
    if not files:
        sys.exit(f"No SQL found in {SUPABASE_DIR}")

    print("Files to apply:")
    for path in files:
        print(f"  - {path.relative_to(PROJECT_ROOT)}")

    if args.check:
        return 0

    statements: list[str] = []
    for path in files:
        statements.extend(split_statements(path.read_text(encoding="utf-8")))

    print(f"\nApplying {len(statements)} statements…")

    if os.environ.get("DATABASE_URL") or connection_string():
        apply_via_postgres(statements)
        print("Done (direct Postgres connection).")
    else:
        apply_via_management_api(statements)
        print("Done (Supabase Management API).")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
