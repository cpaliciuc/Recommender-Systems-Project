"""Diagnostic: does the cached path give the same answer as the pandas path?

Runs the recommender both ways and compares track ids, order and scores.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.services import data, recommender  # noqa: E402

PICKS = ["Radiohead", "Daft Punk", "Arcade Fire"]


def run_pandas(deep_cuts: bool):
    """Force the non-cached path by hiding the cache."""
    original = data.load_cache
    data.load_cache = lambda: None
    recommender.load_cache = lambda: None
    try:
        started = time.monotonic()
        result = recommender.recommend(PICKS, deep_cuts=deep_cuts, top_n=10)
        return result, time.monotonic() - started
    finally:
        data.load_cache = original
        recommender.load_cache = original


def run_cached(deep_cuts: bool):
    started = time.monotonic()
    result = recommender.recommend(PICKS, deep_cuts=deep_cuts, top_n=10)
    return result, time.monotonic() - started


def compare(label: str, pandas_rows, cached_rows) -> bool:
    pandas_ids = [row["id"] for row in pandas_rows]
    cached_ids = [row["id"] for row in cached_rows]
    same_ids = pandas_ids == cached_ids

    score_diffs = []
    for left, right in zip(pandas_rows, cached_rows):
        score_diffs.append(abs(float(left["score"]) - float(right["score"])))
    max_diff = max(score_diffs) if score_diffs else 0.0

    same_artists = all(
        left["primary_artist"] == right["primary_artist"]
        for left, right in zip(pandas_rows, cached_rows)
    )

    ok = same_ids and max_diff < 1e-6 and same_artists
    print(f"  {label}: {'MATCH' if ok else 'DIFFER'}")
    print(f"    same ids: {same_ids}  max score diff: {max_diff:.2e}  same artists: {same_artists}")
    if not same_ids:
        print(f"    pandas: {pandas_ids}")
        print(f"    cached: {cached_ids}")
    return ok


def main() -> int:
    print("Building the pandas path's artist table (slow, once)…")
    started = time.monotonic()
    data.artist_profiles()
    print(f"  took {time.monotonic() - started:.1f}s\n")

    all_ok = True

    for deep_cuts in (False, True):
        label = "deep cuts" if deep_cuts else "normal"
        print(f"--- {label} ---")

        pandas_rows, pandas_time = run_pandas(deep_cuts)
        print(f"  pandas path: {pandas_time:.2f}s")
        cached_rows, cached_time = run_cached(deep_cuts)
        print(f"  cached path: {cached_time:.2f}s")
        print(f"  speedup:    {pandas_time / max(cached_time, 0.001):.1f}x")

        all_ok &= compare(label, pandas_rows, cached_rows)

        if deep_cuts:
            pandas_flags = [row.get("is_deep_cut") for row in pandas_rows]
            cached_flags = [row.get("is_deep_cut") for row in cached_rows]
            print(f"  deep cut flags match: {pandas_flags == cached_flags}")

    print()
    print("All paths agree." if all_ok else "MISMATCH — the cached path is wrong.")
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
