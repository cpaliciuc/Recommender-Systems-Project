"""Artist search and cold-start preset endpoints."""

from fastapi import APIRouter

from ...services.data import load_data, search_artists
from ...services.presets import preset_artists

router = APIRouter()


@router.get("/api/presets")
def presets(name: str = "calm"):
    """Starter artists for calm, surprise, or a mood name."""
    df = load_data()
    artists = preset_artists(df, name.strip().lower())
    images = {}
    if "artist_image_url" in df.columns:
        for artist in artists:
            rows = df[df["primary_artist"] == artist]["artist_image_url"].dropna()
            if not rows.empty:
                images[artist] = rows.iloc[0]
    return {"artists": artists, "images": images}


@router.get("/api/artists/search")
def artists_search(q: str = "", limit: int = 20):
    results = search_artists(q, limit)
    df = load_data()
    for result in results:
        rows = df[df["primary_artist"] == result["name"]]
        if not rows.empty and "artist_image_url" in df.columns:
            urls = rows["artist_image_url"].dropna()
            result["image_url"] = urls.iloc[0] if not urls.empty else None
        else:
            result["image_url"] = None
    return {"artists": results}


@router.get("/api/artists/popular")
def popular_artists(limit: int = 24):
    df = load_data()
    counts = df["primary_artist"].value_counts().head(limit * 3)
    results = []
    for name, count in counts.items():
        if len(results) >= limit:
            break
        rows = df[df["primary_artist"] == name]
        image_url = None
        if "artist_image_url" in df.columns:
            urls = rows["artist_image_url"].dropna()
            if not urls.empty:
                image_url = urls.iloc[0]
        results.append({
            "name": name,
            "track_count": int(count),
            "image_url": image_url,
        })
    return {"artists": results}
