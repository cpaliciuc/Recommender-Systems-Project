"""Verify Supabase access tokens and expose the listener's identity.

The browser signs in with Supabase Auth and sends the resulting access token
as a bearer token. The backend verifies that token locally against the
project's public JWKS — no signing secret required, because Supabase's
newer projects sign with an asymmetric ES256 key and publish the public half.

Why the backend does this at all: previously the browser talked to Supabase
directly, so every route trusted a `user_id` from the request body and any
caller could read or overwrite another listener's profile. Verifying the
token here means the user id is derived from the credential, never supplied.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

import httpx
import jwt
from fastapi import HTTPException, Request, status

from ..config import settings

JWKS_CACHE_SECONDS = 300
_ALGORITHM = "ES256"


@dataclass(frozen=True)
class Listener:
    """The authenticated listener behind a request."""

    user_id: str
    email: str | None = None
    metadata: dict | None = None


class JwksCache:
    """Fetches and caches the project's public signing keys."""

    def __init__(self, url: str, timeout: float = 10.0) -> None:
        self._url = url
        self._timeout = timeout
        self._keys: dict[str, jwt.PyJWK] = {}
        self._fetched_at = 0.0

    def _fetch(self) -> None:
        response = httpx.get(self._url, timeout=self._timeout)
        response.raise_for_status()
        payload = response.json()
        self._keys = {
            key["kid"]: jwt.PyJWK.from_dict(key) for key in payload.get("keys", [])
        }
        self._fetched_at = time.monotonic()

    def signing_key(self, kid: str) -> jwt.PyJWK:
        """Return the key with this id, refetching when the cache is stale."""
        stale = time.monotonic() - self._fetched_at > JWKS_CACHE_SECONDS
        if stale or kid not in self._keys:
            self._fetch()
        if kid not in self._keys:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Unknown signing key. Please sign in again.",
            )
        return self._keys[kid]


_jwks: JwksCache | None = None


def _jwks_cache() -> JwksCache:
    global _jwks
    if _jwks is None:
        url = settings.supabase_jwks_url
        if not url:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Supabase is not configured on the server.",
            )
        _jwks = JwksCache(url)
    return _jwks


def decode_token(token: str) -> dict:
    """Verify a Supabase access token and return its claims."""
    try:
        header = jwt.get_unverified_header(token)
    except jwt.PyJWTError as error:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Malformed access token.",
        ) from error

    kid = header.get("kid")
    if not kid:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Access token is missing a key id.",
        )

    signing_key = _jwks_cache().signing_key(kid)

    try:
        claims = jwt.decode(
            token,
            signing_key.key,
            algorithms=[header.get("alg", _ALGORITHM)],
            audience=settings.supabase_jwt_audience,
            issuer=settings.supabase_jwt_issuer,
            options={"require": ["sub", "exp", "aud", "iss"]},
        )
    except jwt.ExpiredSignatureError as error:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Your session has expired. Please sign in again.",
        ) from error
    except jwt.PyJWTError as error:
        # Log the reason: "invalid token" on its own is impossible to act on.
        print(f"Token rejected: {type(error).__name__}: {error}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid access token.",
        ) from error

    if claims.get("role") != "authenticated":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="This token is not a listener session.",
        )

    return claims


def listener_from_request(request: Request) -> Listener:
    """Pull the bearer token off the request and identify its listener."""
    header = request.headers.get("Authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Sign in to continue.",
        )

    claims = decode_token(token.strip())
    return Listener(
        user_id=str(claims["sub"]),
        email=claims.get("email"),
        metadata=claims.get("user_metadata") or {},
    )
