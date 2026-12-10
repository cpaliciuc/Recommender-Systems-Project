"""Session bootstrap, artist selection, and listener state.

The listener is identified by the bearer token on every route. There is no
`/api/session/restore` any more: the database is the source of truth, so a
reload is just a read.
"""

from __future__ import annotations

import numpy as np
from fastapi import APIRouter, Depends, HTTPException

from ...services import db, listeners
from ...services.auth import Listener, listener_from_request
from ...services.data import load_data
from ...services.presets import preset_artists
from ...schemas import (
    BootstrapRequest,
    ListenerStateResponse,
    SessionRequest,
    TasteArtistsRequest,
)

router = APIRouter()


@router.get("/api/session/state", response_model=ListenerStateResponse)
def session_state(listener: Listener = Depends(listener_from_request)):
    """Everything persisted about the signed-in listener."""
    with db.listener_connection(listener.user_id) as cursor:
        data = db.load_listener_state(cursor, listener.user_id)
    return ListenerStateResponse(**data)


@router.post("/api/session/bootstrap")
def bootstrap(req: BootstrapRequest, listener: Listener = Depends(listener_from_request)):
    """Store signup information and return starter artists."""
    df = load_data()
    state = listeners.load_state(listener.user_id)

    display_name = req.display_name or state.display_name
    age_band = req.age_band or state.age_band
    moods = req.moods or state.moods or []

    listeners.save_identity(listener.user_id, display_name, age_band, moods)

    if moods and state.profile is None:
        listeners.seed_from_moods(listener.user_id, moods)

    starters = []
    if moods:
        starters = preset_artists(df, moods[0])
    if not starters:
        starters = preset_artists(df, "surprise")

    refreshed = listeners.load_state(listener.user_id)

    return {
        "starters": starters,
        "profile": refreshed.profile.tolist() if refreshed.profile is not None else None,
        "moods": moods,
    }


@router.post("/api/session/select-artists")
def select_artists(req: SessionRequest, listener: Listener = Depends(listener_from_request)):
    """Store selected artists and seed the listener's taste profile."""
    try:
        base, profile = listeners.save_selected_artists(listener.user_id, req.artists)
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error

    return {
        "status": "ok",
        "selected": req.artists,
        "profile": profile,
        "base_profile": base,
    }


@router.post("/api/session")
def update_session(req: SessionRequest, listener: Listener = Depends(listener_from_request)):
    """Store the selected artists and the deep-cuts preference."""
    listeners.save_session(listener.user_id, req.artists, req.deep_cuts)
    return {"status": "ok", "selected": req.artists, "deep_cuts": req.deep_cuts}


@router.get("/api/collection")
def collection(listener: Listener = Depends(listener_from_request)):
    """The listener's liked tracks, newest first."""
    with db.listener_connection(listener.user_id) as cursor:
        liked = db.get_liked_tracks(cursor, listener.user_id)
    return {"tracks": liked}


@router.get("/api/taste")
def taste(listener: Listener = Depends(listener_from_request)):
    """The listener's taste vector and the shape it started from."""
    state = listeners.load_state(listener.user_id)
    return {
        "profile": state.profile.tolist() if state.profile is not None else None,
        "base_profile": state.base_profile.tolist() if state.base_profile is not None else None,
    }


@router.get("/api/taste/artists")
def taste_artists(listener: Listener = Depends(listener_from_request)):
    """The artists that shape the recommendations, and the ones opted out.

    `starting` are the artists the listener picked at onboarding.
    `liked` are the artists behind the tracks they liked - the ones they
    discovered through the app. Both can be opted out of.
    """
    state = listeners.load_state(listener.user_id)
    return {
        "starting": state.selected_artists,
        "liked": state.liked_artists,
        "excluded": state.excluded_artists,
    }


@router.post("/api/taste/artists")
def save_taste_artists(
    req: TasteArtistsRequest, listener: Listener = Depends(listener_from_request)
):
    """Store a re-tuned artist selection and the artists opted out of."""
    try:
        base, profile = listeners.save_taste_artists(
            listener.user_id, req.artists, req.excluded_artists
        )
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error

    return {
        "status": "ok",
        "artists": req.artists,
        "excluded_artists": req.excluded_artists,
        "profile": profile or None,
        "base_profile": base or None,
    }


@router.post("/api/taste")
def save_taste_endpoint(payload: dict, listener: Listener = Depends(listener_from_request)):
    """Store a taste vector explicitly."""
    vector = payload.get("profile")
    base_vector = payload.get("base_profile")
    if not vector or not base_vector:
        raise HTTPException(status_code=400, detail="profile and base_profile are required")
    listeners.save_taste(listener.user_id, vector, base_vector)
    return {"status": "ok"}


def _vector_or_none(raw) -> np.ndarray | None:
    if raw is None:
        return None
    return np.asarray(raw, dtype=np.float64)
