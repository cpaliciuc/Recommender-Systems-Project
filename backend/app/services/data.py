"""Data loading and cleaning for the Spotify tracks dataset.

The CSV is 1.2M rows and several of the operations the recommender needs
(parse the artist column, group by artist, count tracks, spot repeated
versions) take tens of seconds and do not depend on the request.

`scripts/build_cache.py` precomputes them into `dataset/cache/` as NumPy
arrays. When the cache is present this module loads it instead of the CSV,
and a recommendation becomes mostly NumPy arithmetic. Without the cache the
app still works — it just pays the cost on first use.
"""

import re
from pathlib import Path

import numpy as np
import pandas as pd

FEATURES = [
    "danceability",
    "energy",
    "acousticness",
    "instrumentalness",
    "valence",
    "tempo_norm",
]

DATASET_PATH = (
    Path(__file__).resolve().parents[3] / "dataset" / "tracks_features.csv"
)
CACHE_DIR = Path(__file__).resolve().parents[3] / "dataset" / "cache"

_df: pd.DataFrame | None = None
_cache: "DatasetCache | None" = None


def _clean(df: pd.DataFrame) -> pd.DataFrame:
    # Drop rows with missing values in key columns
    key_cols = ["id", "name", "artists", "danceability", "energy", "acousticness",
                 "instrumentalness", "valence", "tempo"]
    df = df.dropna(subset=key_cols)
    # Remove duplicate track IDs
    df = df.drop_duplicates(subset=["id"])
    # A tempo of 0 BPM means Spotify could not detect a beat (spoken word,
    # ambient, silence); it is missing, not slow. Left as 0 it would drag
    # those tracks — and their artists' profiles — to one end of the tempo
    # axis, so it is replaced with the median detected tempo.
    df = df.copy()
    detected = df["tempo"] > 0
    df.loc[~detected, "tempo"] = float(df.loc[detected, "tempo"].median())
    # Normalize tempo to 0-1: min(tempo, 250) / 250
    df["tempo_norm"] = df["tempo"].clip(upper=250) / 250.0
    # Clip feature columns to [0, 1]
    for col in ["danceability", "energy", "acousticness", "instrumentalness", "valence"]:
        df[col] = df[col].clip(0, 1)
    # Parse artists list (format: "['Artist A', 'Artist B']")
    df["artist_list"] = df["artists"].apply(_parse_artists)
    df["primary_artist"] = df["artist_list"].apply(lambda lst: lst[0] if lst else "Unknown")
    # The source CSV's `popularity` column is zero for every row and is
    # deliberately unused; familiarity comes from artist catalogue size.
    return df.reset_index(drop=True)


# Words that mark a recording as another version of the same song: a live
# take, a remaster, a mono mix, a radio edit, a remix. "Song - Live at X" and
# "Song (2011 Remaster)" are the same song as "Song" for a listener.
_VERSION_WORDS = (
    r"live|remaster(?:ed)?|mono|stereo|edit|version|demo|bonus|remix|mix"
    r"|acoustic|re-?recorded|take \d+|session"
)
# Cut at the first " - " whose own segment names a version, so a title that
# merely contains a dash ("Wildschütz - Räp - Live") keeps its first part.
_DASH_VERSION = re.compile(
    rf"\s+-\s+(?=[^-]*\b(?:{_VERSION_WORDS})\b).*$", re.IGNORECASE
)
_BRACKET_VERSION = re.compile(
    rf"\s*[\(\[][^\)\]]*\b(?:{_VERSION_WORDS})\b[^\)\]]*[\)\]]", re.IGNORECASE
)


def base_title(name: str) -> str:
    """The song a title refers to, without version markers.

    >>> base_title("Workshop of the Telescopes - Live")
    'workshop of the telescopes'
    >>> base_title("Come Together (Remastered 2009)")
    'come together'
    """
    title = _BRACKET_VERSION.sub("", str(name))
    title = _DASH_VERSION.sub("", title)
    return " ".join(title.lower().split()) or str(name).lower().strip()


def version_duplicate_mask(names: pd.Series, artist_codes: np.ndarray) -> np.ndarray:
    """Rows that repeat a song the same artist already has in the catalogue.

    Two rows are the same song when their base titles match for the same
    primary artist. One row per song survives: the plain title when there
    is one ("Song" beats "Song - Live"), otherwise the shortest title.
    """
    base = names.astype(str).map(base_title)
    title_codes, _ = pd.factorize(base, sort=False)
    keys = title_codes.astype(np.int64) * (int(artist_codes.max()) + 1) + artist_codes
    lengths = names.astype(str).str.len().to_numpy()
    # Sort by song, then by title length: the first row of each song is kept.
    order = np.lexsort((lengths, keys))
    sorted_keys = keys[order]
    first = np.ones(len(order), dtype=bool)
    first[1:] = sorted_keys[1:] != sorted_keys[:-1]
    mask = np.ones(len(names), dtype=bool)
    mask[order[first]] = False
    return mask


def _parse_artists(raw: str) -> list[str]:
    """Parse the artists column which looks like "['A', 'B']"."""
    if not isinstance(raw, str):
        return []
    raw = raw.strip()
    if raw.startswith("[") and raw.endswith("]"):
        inner = raw[1:-1]
        # Split on commas, strip quotes and whitespace
        parts = [p.strip().strip("'\"") for p in inner.split(",") if p.strip()]
        return [p for p in parts if p]
    return [raw.strip("'\"")] if raw else []


class DatasetCache:
    """Precomputed arrays for the dataset, loaded from `dataset/cache/`."""

    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self.features = np.load(directory / "features.npy", mmap_mode="r")
        self.artist_codes = np.load(directory / "artist_codes.npy", mmap_mode="r")
        self.artist_names = np.load(directory / "artist_names.npy", allow_pickle=True)
        self.artist_profiles = np.load(directory / "artist_profiles.npy", mmap_mode="r")
        self.artist_counts = np.load(directory / "artist_counts.npy", mmap_mode="r")
        self.duplicate_mask = np.load(directory / "duplicate_mask.npy", mmap_mode="r")
        self.track_ids = np.load(directory / "track_ids.npy", allow_pickle=True)
        self.track_names = np.load(directory / "track_names.npy", allow_pickle=True)
        self.track_albums = np.load(directory / "track_albums.npy", allow_pickle=True)
        self.track_years = np.load(directory / "track_years.npy", allow_pickle=True)

        self._artist_lookup = {
            str(name): index for index, name in enumerate(self.artist_names)
        }
        self._id_to_row = {
            str(track_id): row for row, track_id in enumerate(self.track_ids)
        }

    # -- lookups ---------------------------------------------------------

    def artist_index(self, name: str) -> int | None:
        return self._artist_lookup.get(name)

    def row_for_track(self, track_id: str) -> int | None:
        return self._id_to_row.get(str(track_id))

    def artist_of_row(self, row: int) -> str:
        return str(self.artist_names[self.artist_codes[row]])

    def track_count_of(self, artist: str) -> int:
        index = self._artist_lookup.get(artist)
        if index is None:
            return 0
        return int(self.artist_counts[index])

    def profile_of(self, artist: str) -> np.ndarray | None:
        index = self._artist_lookup.get(artist)
        if index is None:
            return None
        return np.asarray(self.artist_profiles[index], dtype=np.float64)

    def vector_of_track(self, track_id: str) -> np.ndarray | None:
        row = self.row_for_track(track_id)
        if row is None:
            return None
        return np.asarray(self.features[row], dtype=np.float64)

    def metadata_of_row(self, row: int) -> dict:
        return {
            "id": str(self.track_ids[row]),
            "name": str(self.track_names[row]),
            "primary_artist": self.artist_of_row(row),
            "album": str(self.track_albums[row]) if self.track_albums is not None else "",
            "year": self.track_years[row] if self.track_years is not None else None,
        }


def cache_available() -> bool:
    """True when every cache file is present."""
    required = [
        "features.npy",
        "artist_codes.npy",
        "artist_names.npy",
        "artist_profiles.npy",
        "artist_counts.npy",
        "duplicate_mask.npy",
        "track_ids.npy",
        "track_names.npy",
        "track_albums.npy",
        "track_years.npy",
    ]
    return all((CACHE_DIR / name).exists() for name in required)


def load_cache() -> DatasetCache | None:
    """Load the precomputed cache, or None when it has not been built."""
    global _cache
    if _cache is None:
        if not cache_available():
            return None
        _cache = DatasetCache(CACHE_DIR)
    return _cache


def load_data() -> pd.DataFrame:
    """Load and clean the dataset. Cached after first load."""
    global _df
    if _df is None:
        if not DATASET_PATH.exists():
            raise FileNotFoundError(f"Dataset not found at {DATASET_PATH}")
        df = pd.read_csv(DATASET_PATH, low_memory=False)
        _df = _clean(df)
    return _df


def get_feature_matrix(df: pd.DataFrame | None = None) -> np.ndarray:
    """Return the N x 6 feature matrix as a NumPy array."""
    cache = load_cache()
    if cache is not None:
        return np.asarray(cache.features, dtype=np.float64)
    if df is None:
        df = load_data()
    return df[FEATURES].to_numpy(dtype=np.float64)


def artist_profiles(df: pd.DataFrame | None = None) -> dict[str, np.ndarray]:
    """Mean feature vector per primary artist.

    Served from the disk cache when it exists. Otherwise computed from the
    frame and cached on its ``attrs`` (grouping 1.2M rows takes ~45 seconds,
    and the recommender needs the result on every request).
    """
    cache = load_cache()
    if cache is not None:
        return {
            str(name): np.asarray(cache.artist_profiles[index], dtype=np.float64)
            for index, name in enumerate(cache.artist_names)
        }

    if df is None:
        df = load_data()

    cached = df.attrs.get("_artist_profiles_cache")
    if cached is not None:
        return cached

    profiles: dict[str, np.ndarray] = {}
    grouped = df.groupby("primary_artist")
    for artist, group in grouped:
        profiles[artist] = group[FEATURES].mean().to_numpy(dtype=np.float64)

    df.attrs["_artist_profiles_cache"] = profiles
    return profiles


def artist_index(df: pd.DataFrame | None = None) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Factorised artist columns: ``(codes, names, track_counts)``."""
    cache = load_cache()
    if cache is not None:
        return cache.artist_codes, cache.artist_names, cache.artist_counts

    if df is None:
        df = load_data()

    cached = df.attrs.get("_artist_index_cache")
    if cached is None:
        codes, names = pd.factorize(df["primary_artist"], sort=False)
        codes = codes.astype(np.int32, copy=False)
        counts = np.bincount(codes, minlength=len(names)).astype(np.int64)
        cached = (codes, names, counts)
        df.attrs["_artist_index_cache"] = cached
    return cached


def duplicate_mask(df: pd.DataFrame | None = None) -> np.ndarray:
    """Rows that repeat a song by the same artist (see ``version_duplicate_mask``)."""
    cache = load_cache()
    if cache is not None:
        return np.asarray(cache.duplicate_mask, dtype=bool)

    if df is None:
        df = load_data()

    cached = df.attrs.get("_duplicate_mask_cache")
    if cached is None:
        codes, _, _ = artist_index(df)
        cached = version_duplicate_mask(df["name"], np.asarray(codes))
        df.attrs["_duplicate_mask_cache"] = cached
    return cached


def search_artists(query: str, limit: int = 20) -> list[dict]:
    """Search artists by name substring, ranked by total track count."""
    cache = load_cache()
    if cache is not None:
        query_lower = query.lower().strip()
        names = [str(name) for name in cache.artist_names]
        counts = cache.artist_counts

        if not query_lower:
            order = np.argsort(-counts, kind="stable")[:limit]
        else:
            matching = [index for index, name in enumerate(names) if query_lower in name.lower()]
            matching.sort(key=lambda index: -counts[index])
            order = matching[:limit]

        return [
            {"name": names[index], "track_count": int(counts[index])} for index in order
        ]

    df = load_data()
    query_lower = query.lower().strip()
    if not query_lower:
        # Return most prolific artists
        counts = df["primary_artist"].value_counts().head(limit)
        return [{"name": name, "track_count": int(count)} for name, count in counts.items()]
    mask = df["primary_artist"].str.lower().str.contains(query_lower, na=False)
    subset = df[mask]
    counts = subset["primary_artist"].value_counts().head(limit)
    return [{"name": name, "track_count": int(count)} for name, count in counts.items()]
