"""Recommendation, feedback, and evaluation endpoints.

State comes from the database on every request rather than from a
process-local cache, so the backend can be restarted at any time without
losing a listener's session.
"""

from __future__ import annotations

import numpy as np
from fastapi import APIRouter, Depends, HTTPException

from ...services import listeners
from ...services.auth import Listener, listener_from_request
from ...services.data import artist_profiles, load_data
from ...services.recommender import (
    precision_at_k,
    random_top10,
    recommend,
    track_vector,
    update_profile,
)
from ...schemas import FeedbackRequest, RecommendRequest

router = APIRouter()


@router.post("/api/recommend")
def get_recommendations(req: RecommendRequest, listener: Listener = Depends(listener_from_request)):
    state = listeners.load_state(listener.user_id)

    selected_artists = req.selected_artists or state.selected_artists
    deep_cuts = req.deep_cuts or state.deep_cuts

    # The artist table is expensive to build, so compute it once and hand
    # it to both the recommender and the reason strings.
    profiles = artist_profiles()

    recs = recommend(
        selected_artists=selected_artists,
        user_profile=state.profile,
        deep_cuts=deep_cuts,
        # A track the listener already liked has done its job: it is in the
        # collection now, so it must not come back round in the feed.
        exclude_ids=state.disliked_ids | state.liked_ids,
        profiles=profiles,
        # Artists they opted out of no longer shape the mix, and the artists
        # behind the tracks they liked now do.
        excluded_artists=set(state.excluded_artists),
        extra_artists=state.liked_artists,
    )

    for rec in recs:
        nearest = rec.get("nearest_artist", "")
        score = rec.get("score", 0)
        if nearest and nearest in profiles:
            rec["reason"] = f"Because you picked {nearest} — similarity {score:.0%}"
        else:
            rec["reason"] = f"Similar to your taste — similarity {score:.0%}"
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
def evaluate(listener: Listener = Depends(listener_from_request)):
    """Precision@10: personalized Top 10 vs random Top 10."""
    state = listeners.load_state(listener.user_id)

    personalized = recommend(
        selected_artists=state.selected_artists,
        user_profile=state.profile,
        exclude_ids=state.disliked_ids,
        profiles=artist_profiles(),
    )
    personalized_ids = [rec["id"] for rec in personalized]

    random_recs = random_top10(exclude_ids=state.disliked_ids)
    random_ids = [rec["id"] for rec in random_recs]

    df = load_data()
    relevant = set(state.liked_ids)

    # Relevance = the tracks of the artists the listener picked, plus the
    # artists behind anything they liked. Without this the metric is empty
    # until the first like, and the comparison shows nothing.
    for artist in state.selected_artists:
        rows = df[df["primary_artist"] == artist]["id"].head(20).tolist()
        relevant.update(rows)

    for track_id in state.liked_ids:
        row = df[df["id"] == track_id]
        if not row.empty:
            artist = row.iloc[0]["primary_artist"]
            similar = df[df["primary_artist"] == artist]["id"].head(20).tolist()
            relevant.update(similar)

    p_personalized = precision_at_k(personalized_ids, relevant, k=10)
    p_random = precision_at_k(random_ids, relevant, k=10)

    return {
        "precision_at_10": {
            "personalized": round(p_personalized, 4),
            "random": round(p_random, 4),
        },
        "personalized_tracks": [rec["name"] for rec in personalized],
        "random_tracks": [rec["name"] for rec in random_recs],
        "relevant_count": len(relevant),
    }


def _to_list(vector) -> list[float] | None:
    if vector is None:
        return None
    if isinstance(vector, np.ndarray):
        return vector.tolist()
    return list(vector)
