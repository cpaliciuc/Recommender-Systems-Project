"""Build a vectorized cache of the dataset, once.

The recommender does the same heavy work on every request: parse the artist
column, group 1.2M rows per artist, find repeated versions, count tracks.
Doing that per request costs ~50 seconds; doing it once and caching it on
disk costs nothing after the first build.

This script writes a small set of files next to the CSV:

    dataset/cache/features.npy       (n, 6) float32 feature matrix
    dataset/cache/artist_codes.npy   (n,)   int32 artist id per row
    dataset/cache/artist_names.npy   (a,)   artist name per artist id
    dataset/cache/artist_profiles.npy(a, 6) float32 mean vector per artist
    dataset/cache/artist_counts.npy  (a,)   int32 tracks per artist
    dataset/cache/track_ids.npy      (n,)   track id per row
    dataset/cache/track_names.npy    (n,)   track name per row
    dataset/cache/track_albums.npy   (n,)   album per row
    dataset/cache/track_years.npy    (n,)   year per row
    dataset/cache/duplicate_mask.npy (n,)   bool: row repeats an earlier one

Run it after changing the CSV:

    .venv\\Scripts\\python.exe backend\\scripts\\build_cache.py

The backend uses the cache automatically when it is present.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.services.data import (  # noqa: E402
    DATASET_PATH,
    FEATURES,
    _clean,
)

CACHE_DIR = PROJECT_ROOT / "dataset" / "cache"


def build() -> int:
    if not DATASET_PATH.exists():
        print(f"Dataset not found at {DATASET_PATH}")
        return 1

    CACHE_DIR.mkdir(parents=True, exist_ok=True)

    started = time.monotonic()
    print(f"Reading {DATASET_PATH.name}…")
    frame = pd.read_csv(DATASET_PATH, low_memory=False)
    print(f"  read in {time.monotonic() - started:.1f}s ({len(frame)} rows)")

    started = time.monotonic()
    frame = _clean(frame)
    print(f"  cleaned in {time.monotonic() - started:.1f}s ({len(frame)} rows)")

    # --- features -------------------------------------------------------
    started = time.monotonic()
    features = frame[FEATURES].to_numpy(dtype=np.float32)
    np.save(CACHE_DIR / "features.npy", features)
    print(f"  features.npy in {time.monotonic() - started:.1f}s {features.shape}")

    # --- artists --------------------------------------------------------
    started = time.monotonic()
    codes, names = pd.factorize(frame["primary_artist"], sort=False)
    codes = codes.astype(np.int32, copy=False)
    counts = np.bincount(codes, minlength=len(names)).astype(np.int32)
    np.save(CACHE_DIR / "artist_codes.npy", codes)
    np.save(CACHE_DIR / "artist_names.npy", names.to_numpy(dtype=object))
    np.save(CACHE_DIR / "artist_counts.npy", counts)
    print(f"  artist index in {time.monotonic() - started:.1f}s ({len(names)} artists)")

    started = time.monotonic()
    grouped = frame.groupby("primary_artist", observed=True)[FEATURES].mean()
    profiles = grouped.reindex(names).to_numpy(dtype=np.float32)
    np.save(CACHE_DIR / "artist_profiles.npy", profiles)
    print(f"  artist_profiles.npy in {time.monotonic() - started:.1f}s {profiles.shape}")

    # --- repeated versions ----------------------------------------------
    started = time.monotonic()
    name_codes, _ = pd.factorize(frame["name"], sort=False)
    keys = name_codes.astype(np.int64) * (int(codes.max()) + 1) + codes
    _, first_seen = np.unique(keys, return_index=True)
    mask = np.ones(len(frame), dtype=bool)
    mask[first_seen] = False
    np.save(CACHE_DIR / "duplicate_mask.npy", mask)
    print(f"  duplicate_mask.npy in {time.monotonic() - started:.1f}s")

    # --- per-track metadata ---------------------------------------------
    started = time.monotonic()
    np.save(CACHE_DIR / "track_ids.npy", frame["id"].to_numpy(dtype=object))
    np.save(CACHE_DIR / "track_names.npy", frame["name"].to_numpy(dtype=object))
    np.save(
        CACHE_DIR / "track_albums.npy",
        frame["album"].to_numpy(dtype=object) if "album" in frame.columns else None,
    )
    np.save(
        CACHE_DIR / "track_years.npy",
        frame["year"].to_numpy(dtype=object) if "year" in frame.columns else None,
    )
    print(f"  track metadata in {time.monotonic() - started:.1f}s")

    total = sum(path.stat().st_size for path in CACHE_DIR.glob("*.npy"))
    print(f"\nCache written to {CACHE_DIR} ({total / 1024 / 1024:.1f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(build())
