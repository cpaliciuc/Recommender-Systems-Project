"""User profile and recommender feature endpoints."""

from fastapi import APIRouter, Depends

from ...services import listeners
from ...services.auth import Listener, listener_from_request
from ...services.data import FEATURES
from ...schemas import ProfileResponse

router = APIRouter()


@router.get("/api/profile", response_model=ProfileResponse)
def get_profile(listener: Listener = Depends(listener_from_request)):
    state = listeners.load_state(listener.user_id)
    return ProfileResponse(
        profile=state.profile.tolist() if state.profile is not None else None,
        base_profile=state.base_profile.tolist() if state.base_profile is not None else None,
        liked_count=len(state.liked_ids),
        disliked_count=len(state.disliked_ids),
        selected_artists=state.selected_artists,
        display_name=state.display_name,
        age_band=state.age_band,
        moods=state.moods,
    )


@router.get("/api/features")
def get_features():
    return {"features": FEATURES}
