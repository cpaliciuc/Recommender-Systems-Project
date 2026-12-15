"""Postgres access for the listener tables.

The backend connects with the project's database credentials. Those
credentials are the `postgres` role, which bypasses row-level security — so
every query here deliberately *drops to the `authenticated` role* and installs
the listener's JWT claims first:

    set local role authenticated;
    select set_config('request.jwt.claims', '{"sub":"<uuid>",...}', true);

That makes `auth.uid()` return the listener's id and re-enables the RLS
policies in supabase/schema.sql. The backend therefore cannot read or write
another listener's rows even by accident: the database still refuses.

Rows the listener owns are addressed by `auth.uid()`, never by a value
arrived in the request body.
"""

from __future__ import annotations

import json
from contextlib import contextmanager
from typing import Any, Iterator

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from ..config import settings

_pool: ConnectionPool | None = None


def _get_pool() -> ConnectionPool:
    global _pool
    if _pool is None:
        if not settings.database_configured:
            raise RuntimeError(
                "No database connection configured. Set DATABASE_URL (or host, "
                "port, database, user, password) in backend/.env."
            )
        _pool = ConnectionPool(
            conninfo=settings.database_url,
            min_size=1,
            max_size=8,
            kwargs={"row_factory": dict_row, "autocommit": False},
            # Supabase closes connections that sit idle (overnight, say). Test
            # each one before handing it out, so a dead connection is replaced
            # instead of failing the request with a 500.
            check=ConnectionPool.check_connection,
            # Retire idle connections well before the server does.
            max_idle=120,
            open=True,
        )
    return _pool


def close_pool() -> None:
    """Close the pool. Called when the app shuts down."""
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None


@contextmanager
def listener_connection(user_id: str) -> Iterator[psycopg.Cursor]:
    """A cursor that acts as the given listener, with RLS in force.

    The transaction is committed on success and rolled back on error, so a
    failed request never leaves half a listener's data behind.
    """
    pool = _get_pool()
    with pool.connection() as connection:
        with connection.cursor() as cursor:
            claims = json.dumps({"sub": user_id, "role": "authenticated"})
            cursor.execute("set local role authenticated")
            cursor.execute(
                "select set_config('request.jwt.claims', %s, true)", (claims,)
            )
            cursor.execute("select set_config('request.jwt.claim.sub', %s, true)", (user_id,))
            yield cursor
        connection.commit()


@contextmanager
def service_connection() -> Iterator[psycopg.Cursor]:
    """A cursor with full database access, for maintenance tasks only.

    Never use this for listener data: it bypasses row-level security.
    """
    pool = _get_pool()
    with pool.connection() as connection:
        with connection.cursor() as cursor:
            yield cursor
        connection.commit()


def _rows(cursor: psycopg.Cursor) -> list[dict]:
    return list(cursor.fetchall())


# ---------------------------------------------------------------------------
# Profiles
# ---------------------------------------------------------------------------


def get_profile(cursor: psycopg.Cursor, user_id: str) -> dict | None:
    cursor.execute(
        """
        select display_name, age_band, moods
        from public.profiles
        where id = auth.uid()
        """,
    )
    return cursor.fetchone()


def upsert_profile(
    cursor: psycopg.Cursor,
    user_id: str,
    display_name: str | None,
    age_band: str | None,
    moods: list[str],
) -> None:
    cursor.execute(
        """
        insert into public.profiles (id, display_name, age_band, moods)
        values (auth.uid(), %s, %s, %s)
        on conflict (id) do update
          set display_name = excluded.display_name,
              age_band = excluded.age_band,
              moods = excluded.moods
        """,
        (display_name, age_band, moods),
    )


# ---------------------------------------------------------------------------
# Sessions
# ---------------------------------------------------------------------------


def get_session(cursor: psycopg.Cursor, user_id: str) -> dict | None:
    cursor.execute(
        """
        select selected_artists, excluded_artists, deep_cuts
        from public.sessions
        where user_id = auth.uid()
        """,
    )
    return cursor.fetchone()


def upsert_session(
    cursor: psycopg.Cursor,
    user_id: str,
    selected_artists: list[str],
    deep_cuts: bool,
    excluded_artists: list[str] | None = None,
) -> None:
    cursor.execute(
        """
        insert into public.sessions (user_id, selected_artists, excluded_artists, deep_cuts)
        values (auth.uid(), %s, %s, %s)
        on conflict (user_id) do update
          set selected_artists = excluded.selected_artists,
              excluded_artists = excluded.excluded_artists,
              deep_cuts = excluded.deep_cuts
        """,
        (selected_artists, excluded_artists or [], deep_cuts),
    )


# ---------------------------------------------------------------------------
# Taste profiles
# ---------------------------------------------------------------------------


def get_taste(cursor: psycopg.Cursor, user_id: str) -> dict | None:
    cursor.execute(
        """
        select vector, base_vector
        from public.taste_profiles
        where user_id = auth.uid()
        """,
    )
    return cursor.fetchone()


def upsert_taste(
    cursor: psycopg.Cursor, user_id: str, vector: list[float], base_vector: list[float]
) -> None:
    cursor.execute(
        """
        insert into public.taste_profiles (user_id, vector, base_vector)
        values (auth.uid(), %s, %s)
        on conflict (user_id) do update
          set vector = excluded.vector,
              base_vector = excluded.base_vector
        """,
        (vector, base_vector),
    )


# ---------------------------------------------------------------------------
# Feedback
# ---------------------------------------------------------------------------


def get_feedback(cursor: psycopg.Cursor, user_id: str) -> list[dict]:
    cursor.execute(
        """
        select track_id, track_name, artist, action
        from public.feedback
        where user_id = auth.uid()
        order by created_at desc
        """
    )
    return _rows(cursor)


def set_feedback(
    cursor: psycopg.Cursor,
    user_id: str,
    track_id: str,
    track_name: str | None,
    artist: str | None,
    action: str | None,
) -> None:
    """Mirror public.set_listener_feedback, but as the listener's own role."""
    cursor.execute(
        "select public.set_listener_feedback(%s, %s, %s, %s)",
        (track_id, track_name, artist, action),
    )


def get_liked_tracks(cursor: psycopg.Cursor, user_id: str) -> list[dict]:
    cursor.execute(
        """
        select track_id, track_name, artist
        from public.feedback
        where user_id = auth.uid() and action = 'like'
        order by created_at desc
        """
    )
    return _rows(cursor)


# ---------------------------------------------------------------------------
# Evaluation study
# ---------------------------------------------------------------------------


def insert_evaluation(
    cursor: psycopg.Cursor,
    user_id: str,
    k: int,
    personalized_ids: list[str],
    random_ids: list[str],
    liked_ids: list[str],
    personalized_hits: int,
    random_hits: int,
) -> None:
    cursor.execute(
        """
        insert into public.evaluations
          (user_id, k, personalized_ids, random_ids, liked_ids,
           personalized_hits, random_hits)
        values (auth.uid(), %s, %s, %s, %s, %s, %s)
        """,
        (k, personalized_ids, random_ids, liked_ids, personalized_hits, random_hits),
    )


def evaluation_summary(cursor: psycopg.Cursor) -> dict:
    """Aggregates over every participant; no row identifies anyone."""
    cursor.execute("select * from public.evaluation_summary()")
    row = cursor.fetchone() or {}
    return {
        "participants": int(row.get("participants") or 0),
        "evaluations": int(row.get("evaluations") or 0),
        "mean_personalized": float(row.get("mean_personalized") or 0.0),
        "mean_random": float(row.get("mean_random") or 0.0),
    }


# ---------------------------------------------------------------------------
# Listener state (one round trip for the whole thing)
# ---------------------------------------------------------------------------


def load_listener_state(cursor: psycopg.Cursor, user_id: str) -> dict[str, Any]:
    """Read everything the app keeps about a listener, in one transaction."""
    profile = get_profile(cursor, user_id)
    session = get_session(cursor, user_id)
    taste = get_taste(cursor, user_id)
    feedback = get_feedback(cursor, user_id)

    return {
        "profile": profile,
        "session": session,
        "taste": taste,
        "feedback": feedback,
    }
