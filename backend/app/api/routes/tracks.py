"""Track search and lookup endpoints."""

import re

import pandas as pd
from fastapi import APIRouter, Query

from ...schemas import TrackLookupRequest
from ...services.data import load_data

router = APIRouter()


@router.get("/api/tracks/search")
def search_tracks(q: str = Query(min_length=1), limit: int = Query(default=24, ge=1, le=100)):
    """Search the local catalog by track or primary artist."""
    df = load_data()
    query = re.escape(q.strip())
    mask = df["name"].str.contains(query, case=False, na=False)
    mask |= df["primary_artist"].str.contains(query, case=False, na=False)
    result = df.loc[mask]
    # Best-known artists first: the dataset's popularity column is all zeros,
    # so catalogue size is the only meaningful familiarity signal.
    counts = df["primary_artist"].value_counts()
    order = result["primary_artist"].map(counts)
    result = result.assign(_count=order).sort_values("_count", ascending=False).head(limit)
    return {"tracks": _track_records(result)}


@router.post("/api/tracks/lookup")
def lookup_tracks(req: TrackLookupRequest):
    """Return catalog records for saved track IDs."""
    if not req.ids:
        return {"tracks": []}
    df = load_data()
    result = df[df["id"].astype(str).isin(req.ids)]
    records = _track_records(result)
    by_id = {track["id"]: track for track in records}
    return {"tracks": [by_id[track_id] for track_id in req.ids if track_id in by_id]}


def _track_records(df: pd.DataFrame) -> list[dict]:
    columns = ["id", "name", "primary_artist", "album", "year"]
    for optional in ("artist_image_url", "album_cover_url"):
        if optional in df.columns:
            columns.append(optional)
    records = df[columns].astype(object).where(pd.notna(df[columns]), None).to_dict(
        orient="records"
    )
    for record in records:
        record["id"] = str(record["id"])
    return records
