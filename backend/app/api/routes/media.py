"""On-demand artwork and preview lookup endpoints."""

from concurrent.futures import ThreadPoolExecutor

from fastapi import APIRouter, Query

from ...schemas import ArtistMediaRequest, TrackMediaRequest
from ...services.deezer import artist_image, track_media

router = APIRouter()


@router.get("/api/media/artist")
def get_artist_media(name: str = Query(min_length=1, max_length=200)):
    return artist_image(name.strip())


@router.post("/api/media/artists")
def get_artist_media_batch(req: ArtistMediaRequest):
    """Portraits for several artists in one round trip."""
    names = [name.strip() for name in req.artists if name and name.strip()]
    with ThreadPoolExecutor(max_workers=5) as executor:
        results = list(
            executor.map(lambda name: (name, artist_image(name)), names)
        )
    return {"media": dict(results)}


@router.post("/api/media/tracks")
def get_track_media(req: TrackMediaRequest):
    tracks = req.tracks
    with ThreadPoolExecutor(max_workers=5) as executor:
        results = list(
            executor.map(
                lambda track: (
                    track.id,
                    track_media(track.artist, track.name, track.album or ""),
                ),
                tracks,
            )
        )
    return {"media": dict(results)}
