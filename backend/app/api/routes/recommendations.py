"""Recommendation, feedback, and evaluation endpoints.

State comes from the database on every request rather than from a
process-local cache, so the backend can be restarted at any time without
losing a listener's session.
"""

from __future__ import annotations

import random

import numpy as np
from fastapi import APIRouter, Depends, HTTPException

from ...services import db, listeners
from ...services.auth import Listener, listener_from_request
from ...services.data import artist_profiles
from ...services.recommender import (
    MAX_LIKED_REFERENCES,
    TOP_N,
    precision_at_k,
    random_tracks,
    recommend,
    exploration_round,
    track_vector,
    update_profile,
)
from ...schemas import EvaluationSubmit, FeedbackRequest, RecommendRequest

router = APIRouter()


def liked_references(state: listeners.ListenerState) -> list[tuple[str, np.ndarray]]:
    """The listener's most recent likes as (label, vector) reference points.

    A like of an artist the listener has since opted out of no longer
    steers the mix.
    """
    excluded = {a.lower() for a in state.excluded_artists}
    references = []
    for track in state.liked_tracks:
        if track["artist"].lower() in excluded:
            continue
        vector = track_vector(track["id"])
        if vector is None:
            continue
        label = f"{track['name']} by {track['artist']}" if track["artist"] else track["name"]
        references.append((label, vector))
        if len(references) >= MAX_LIKED_REFERENCES:
            break
    return references


def _recommend_for(state: listeners.ListenerState, selected_artists, deep_cuts: bool):
    """The listener's Top 10, from everything their state says about them."""
    return recommend(
        selected_artists=selected_artists,
        user_profile=state.profile,
        base_profile=state.base_profile,
        deep_cuts=deep_cuts,
        # A track the listener already liked has done its job: it is in the
        # collection now, so it must not come back round in the feed.
        exclude_ids=state.disliked_ids | state.liked_ids,
        # The artist table is expensive to build, so compute it once.
        profiles=artist_profiles(),
        # Artists they opted out of no longer shape the mix; each recent like
        # steers it by its own sound, and its artist is not suggested again.
        excluded_artists=set(state.excluded_artists),
        known_artists=state.liked_artists,
        liked_tracks=liked_references(state),
        explore=exploration_round(len(state.liked_ids), len(state.disliked_ids)),
    )


@router.post("/api/recommend")
def get_recommendations(req: RecommendRequest, listener: Listener = Depends(listener_from_request)):
    state = listeners.load_state(listener.user_id)

    selected_artists = req.selected_artists or state.selected_artists
    deep_cuts = req.deep_cuts or state.deep_cuts

    recs = _recommend_for(state, selected_artists, deep_cuts)
    for rec in recs:
        for key in ["artist_image_url", "album_cover_url"]:
            if rec.get(key) is None:
                rec[key] = ""

    return {"recommendations": recs}


@router.post("/api/feedback")
def submit_feedback(req: FeedbackRequest, listener: Listener = Depends(listener_from_request)):
    """Record a like or dislike and move the taste profile towards it."""
    state = listeners.load_state(listener.user_id)
    action = req.action

    if action == "unlike":
        listeners.record_feedback(
            listener.user_id, req.track_id, req.track_name, req.artist, None
        )
        return {"status": "unliked", "profile": _to_list(state.profile)}

    if action == "like":
        vector = track_vector(req.track_id)
        if vector is None:
            raise HTTPException(status_code=404, detail="Track not found")
        new_profile = update_profile(state.profile, vector)
        listeners.record_feedback(
            listener.user_id, req.track_id, req.track_name, req.artist, "like"
        )
        base = state.base_profile if state.base_profile is not None else new_profile
        listeners.save_taste(listener.user_id, new_profile.tolist(), base.tolist())
        return {"status": "liked", "profile": new_profile.tolist()}

    if action == "dislike":
        listeners.record_feedback(
            listener.user_id, req.track_id, req.track_name, req.artist, "dislike"
        )
        return {"status": "disliked"}

    raise HTTPException(status_code=400, detail="Action must be 'like' or 'dislike'")


@router.get("/api/evaluate")
def evaluation_round(listener: Listener = Depends(listener_from_request)):
    """Twenty tracks for the blind study: the personal Top 10 and a random 10.

    They are shuffled together so the participant cannot tell which list a
    track came from. `source` is returned for scoring the answers; the
    interface keeps it hidden until the participant submits.
    """
    state = listeners.load_state(listener.user_id)
    personalized = _recommend_for(state, state.selected_artists, False)

    rated = state.disliked_ids | state.liked_ids
    hidden = (
        set(state.selected_artists)
        | set(state.liked_artists)
        | set(state.excluded_artists)
    )
    personal_ids = {str(rec["id"]) for rec in personalized}
    baseline = random_tracks(
        hidden_artists=hidden,
        exclude_ids=rated | personal_ids,
        top_n=TOP_N,
    )

    items = [
        {**_study_item(rec), "source": "personalized"} for rec in personalized
    ] + [{**_study_item(rec), "source": "random"} for rec in baseline]
    random.shuffle(items)
    return {"k": TOP_N, "items": items}


@router.post("/api/evaluate")
def submit_evaluation(
    req: EvaluationSubmit, listener: Listener = Depends(listener_from_request)
):
    """Score one participant's answers and add them to the study."""
    liked = set(req.liked_ids)
    k = max(len(req.personalized_ids), len(req.random_ids))
    p_personalized = precision_at_k(req.personalized_ids, liked, k=k)
    p_random = precision_at_k(req.random_ids, liked, k=k)

    with db.listener_connection(listener.user_id) as cursor:
        db.insert_evaluation(
            cursor,
            listener.user_id,
            k,
            req.personalized_ids,
            req.random_ids,
            sorted(liked),
            round(p_personalized * k),
            round(p_random * k),
        )
        summary = db.evaluation_summary(cursor)

    return {
        "precision_at_10": {
            "personalized": round(p_personalized, 4),
            "random": round(p_random, 4),
        },
        "summary": summary,
    }


@router.get("/api/evaluate/summary")
def evaluation_results(listener: Listener = Depends(listener_from_request)):
    """The study so far, across every participant."""
    with db.listener_connection(listener.user_id) as cursor:
        return db.evaluation_summary(cursor)


def _study_item(rec: dict) -> dict:
    return {
        "id": str(rec["id"]),
        "name": rec.get("name"),
        "primary_artist": rec.get("primary_artist"),
        "album": rec.get("album"),
        "year": rec.get("year"),
    }


def _to_list(vector) -> list[float] | None:
    if vector is None:
        return None
    if isinstance(vector, np.ndarray):
        return vector.tolist()
    return list(vector)
