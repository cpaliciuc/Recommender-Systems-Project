"""API request and response models.

Note the absence of `user_id` on the request bodies: the listener is
identified by the bearer token, never by a value the client supplies.
"""

from pydantic import BaseModel, Field


class RecommendRequest(BaseModel):
    selected_artists: list[str] | None = None
    deep_cuts: bool = False


class FeedbackRequest(BaseModel):
    track_id: str
    track_name: str | None = None
    artist: str | None = None
    action: str


class EvaluationSubmit(BaseModel):
    """One participant's answers in the blind Top 10 study."""

    personalized_ids: list[str] = Field(min_length=1, max_length=50)
    random_ids: list[str] = Field(min_length=1, max_length=50)
    liked_ids: list[str] = Field(default_factory=list, max_length=100)


class TrackMediaInput(BaseModel):
    id: str
    name: str
    artist: str
    album: str | None = None


class TrackMediaRequest(BaseModel):
    tracks: list[TrackMediaInput] = Field(max_length=30)


class ArtistMediaRequest(BaseModel):
    artists: list[str] = Field(max_length=40)


class TrackLookupRequest(BaseModel):
    ids: list[str] = Field(max_length=100)


class ProfileResponse(BaseModel):
    profile: list[float] | None
    base_profile: list[float] | None
    liked_count: int
    disliked_count: int
    selected_artists: list[str]
    display_name: str | None
    age_band: str | None
    moods: list[str]


class BootstrapRequest(BaseModel):
    display_name: str | None = None
    age_band: str | None = None
    moods: list[str] = Field(default_factory=list)


class SessionRequest(BaseModel):
    artists: list[str] = Field(default_factory=list)
    deep_cuts: bool = False


class TasteArtistsRequest(BaseModel):
    """A re-tuned artist selection and the artists opted out of."""

    artists: list[str] = Field(default_factory=list)
    excluded_artists: list[str] = Field(default_factory=list)


class ListenerStateResponse(BaseModel):
    """Everything the app persists about a listener."""

    profile: dict | None = None
    session: dict | None = None
    taste: dict | None = None
    feedback: list[dict] = Field(default_factory=list)
