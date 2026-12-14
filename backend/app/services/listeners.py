"""Listener state, read from and written to Postgres.

This replaces the old in-memory mirror (services/state.py). The database is
now the single source of truth: there is no process-local cache to keep in
sync, and nothing to rehydrate on login. A restarted backend picks up
exactly where it left off because the rows were always there.

The recommender still needs a taste vector on every request, so it is read
from the database alongside the rest of the listener's state.
"""

from __future__ import annotations

import numpy as np

from . import db
from .data import artist_profiles
from .presets import MOOD_PROFILES


def _vector(raw: list[float] | None) -> np.ndarray | None:
    if raw is None:
        return None
    return np.asarray(raw, dtype=np.float64)


class ListenerState:
    """A snapshot of one listener's persisted state."""

    def __init__(self, user_id: str) -> None:
        self.user_id = user_id
        self.display_name: str | None = None
        self.age_band: str | None = None
        self.moods: list[str] = []
        self.selected_artists: list[str] = []
        self.excluded_artists: list[str] = []
        self.deep_cuts: bool = False
        self.profile: np.ndarray | None = None
        self.base_profile: np.ndarray | None = None
        self.liked_ids: set[str] = set()
        self.disliked_ids: set[str] = set()
        self.liked_artists: list[str] = []
        # Liked tracks, newest first: {"id", "name", "artist"}.
        self.liked_tracks: list[dict] = []


def load_state(user_id: str) -> ListenerState:
    """Read the listener's state from the database."""
    state = ListenerState(user_id)
    with db.listener_connection(user_id) as cursor:
        data = db.load_listener_state(cursor, user_id)

    profile = data.get("profile") or {}
    state.display_name = profile.get("display_name")
    state.age_band = profile.get("age_band")
    state.moods = list(profile.get("moods") or [])

    session = data.get("session") or {}
    state.selected_artists = list(session.get("selected_artists") or [])
    state.excluded_artists = list(session.get("excluded_artists") or [])
    state.deep_cuts = bool(session.get("deep_cuts"))

    taste = data.get("taste") or {}
    state.profile = _vector(taste.get("vector"))
    state.base_profile = _vector(taste.get("base_vector"))

    for entry in data.get("feedback") or []:
        track_id = str(entry.get("track_id"))
        if entry.get("action") == "like":
            state.liked_ids.add(track_id)
            state.liked_tracks.append(
                {
                    "id": track_id,
                    "name": entry.get("track_name") or "a track",
                    "artist": (entry.get("artist") or "").strip(),
                }
            )
        elif entry.get("action") == "dislike":
            state.disliked_ids.add(track_id)

    # The artists behind the tracks the listener liked. These are the ones
    # they discovered through the app, so they shape the recommendations
    # just like the artists they picked at onboarding.
    seen: set[str] = set()
    for entry in data.get("feedback") or []:
        artist = (entry.get("artist") or "").strip()
        if entry.get("action") != "like" or not artist:
            continue
        key = artist.lower()
        if key in seen:
            continue
        seen.add(key)
        state.liked_artists.append(artist)

    return state


def save_identity(
    user_id: str, display_name: str | None, age_band: str | None, moods: list[str]
) -> None:
    """Store the signup details."""
    with db.listener_connection(user_id) as cursor:
        db.upsert_profile(cursor, user_id, display_name, age_band, moods)


def seed_from_moods(user_id: str, moods: list[str]) -> list[float] | None:
    """Set the starting taste shape from the listener's moods."""
    from .data import FEATURES

    vectors = [
        np.array([MOOD_PROFILES[mood][feature] for feature in FEATURES])
        for mood in moods
        if mood in MOOD_PROFILES
    ]
    if not vectors:
        return None

    base = np.mean(vectors, axis=0).tolist()
    with db.listener_connection(user_id) as cursor:
        db.upsert_taste(cursor, user_id, base, base)
    return base


def save_selected_artists(user_id: str, artists: list[str]) -> tuple[list[float], list[float]]:
    """Store the chosen artists and seed their taste profile.

    Re-picking artists means the listener's taste has changed, so the
    profile is reset to the mean of the new artists rather than being
    carried over from the old ones. The deep-cuts preference and the
    opt-out list are kept - neither is part of the taste.
    """
    profiles = artist_profiles()
    vectors = [profiles[artist] for artist in artists if artist in profiles]
    if not vectors:
        raise ValueError("None of the selected artists are in the catalogue.")

    base = np.mean(vectors, axis=0).tolist()
    with db.listener_connection(user_id) as cursor:
        db.upsert_session(
            cursor,
            user_id,
            artists,
            _current_deep_cuts(cursor, user_id),
            _current_exclusions(cursor, user_id),
        )
        db.upsert_taste(cursor, user_id, base, base)
    return base, base


def save_taste_artists(
    user_id: str, artists: list[str], excluded_artists: list[str]
) -> tuple[list[float], list[float]]:
    """Store a re-tuned artist selection and the artists opted out of.

    The taste profile is re-seeded from the artists that are still active,
    so the recommendations follow the new selection instead of drifting
    back towards the old one.
    """
    profiles = artist_profiles()
    excluded = {a.lower() for a in excluded_artists}
    active = [artist for artist in artists if artist.lower() not in excluded]

    vectors = [profiles[artist] for artist in active if artist in profiles]
    base = np.mean(vectors, axis=0).tolist() if vectors else None

    with db.listener_connection(user_id) as cursor:
        db.upsert_session(
            cursor,
            user_id,
            artists,
            _current_deep_cuts(cursor, user_id),
            excluded_artists,
        )
        if base is not None:
            db.upsert_taste(cursor, user_id, base, base)
    return (base or []), (base or [])


def _current_deep_cuts(cursor, user_id: str) -> bool:
    cursor.execute(
        "select deep_cuts from public.sessions where user_id = auth.uid()"
    )
    row = cursor.fetchone()
    return bool(row["deep_cuts"]) if row else False


def _current_exclusions(cursor, user_id: str) -> list[str]:
    cursor.execute(
        "select excluded_artists from public.sessions where user_id = auth.uid()"
    )
    row = cursor.fetchone()
    return list(row["excluded_artists"] or []) if row else []


def save_session(user_id: str, artists: list[str], deep_cuts: bool) -> None:
    """Store the selected artists and the deep-cuts preference.

    The artist opt-outs are left alone: this only changes the deep-cuts
    flag, and wiping the opt-outs as a side effect of toggling a
    discovery mode would be a nasty surprise.
    """
    with db.listener_connection(user_id) as cursor:
        db.upsert_session(
            cursor,
            user_id,
            artists,
            deep_cuts,
            _current_exclusions(cursor, user_id),
        )


def save_taste(user_id: str, vector: list[float], base_vector: list[float]) -> None:
    with db.listener_connection(user_id) as cursor:
        db.upsert_taste(cursor, user_id, vector, base_vector)


def record_feedback(
    user_id: str, track_id: str, track_name: str | None, artist: str | None, action: str | None
) -> None:
    """Persist a like, dislike, or the removal of a previous like."""
    with db.listener_connection(user_id) as cursor:
        db.set_feedback(cursor, user_id, track_id, track_name, artist, action)
