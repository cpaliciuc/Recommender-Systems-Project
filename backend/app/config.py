"""Server configuration, read once from backend/.env.

The values here are secrets and must never reach the browser. The frontend
has its own VITE_* variables; those are public by design.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
ENV_FILE = PROJECT_ROOT / "backend" / ".env"


def _database_url() -> str | None:
    """Build a Postgres connection string from .env.

    Accepts a full DATABASE_URL or the discrete libpq variables
    (host, port, database, user, password) that Supabase's dashboard shows.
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


@dataclass(frozen=True)
class Settings:
    database_url: str | None
    supabase_url: str | None
    supabase_jwt_audience: str
    supabase_jwt_issuer: str | None
    supabase_jwks_url: str | None

    @property
    def database_configured(self) -> bool:
        return bool(self.database_url)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    load_dotenv(ENV_FILE, override=False)

    supabase_url = (os.environ.get("SUPABASE_URL") or "").strip() or None
    if supabase_url:
        supabase_url = supabase_url.rstrip("/")

    issuer = (os.environ.get("SUPABASE_JWT_ISSUER") or "").strip() or None
    if issuer is None and supabase_url:
        issuer = f"{supabase_url}/auth/v1"

    jwks_url = (os.environ.get("SUPABASE_JWKS_URL") or "").strip() or None
    if jwks_url is None and supabase_url:
        jwks_url = f"{supabase_url}/auth/v1/.well-known/jwks.json"

    return Settings(
        database_url=_database_url(),
        supabase_url=supabase_url,
        supabase_jwt_audience=os.environ.get("SUPABASE_JWT_AUDIENCE", "authenticated"),
        supabase_jwt_issuer=issuer,
        supabase_jwks_url=jwks_url,
    )


settings = get_settings()
