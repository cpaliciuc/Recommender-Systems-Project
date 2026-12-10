"""Core recommendation engine: content-based filtering on 6 audio features.

The dataset is 1.2M rows, and the work this engine does — parse artists,
group them, count their tracks, find repeated versions — does not depend on
the request. Those steps live in `services/data.py` and are precomputed into
`dataset/cache/` by `scripts/build_cache.py`, so a request is mostly NumPy
arithmetic over the cached arrays.
"""

import numpy as np

from .data import (
    FEATURES,
    artist_profiles,
    duplicate_mask,
    get_feature_matrix,
    load_cache,
    load_data,
)

MAX_TRACKS_PER_ARTIST = 2
TOP_N = 10


def recommend(
    selected_artists: list[str],
    user_profile: np.ndarray | None = None,
    deep_cuts: bool = False,
    exclude_ids: set[str] | None = None,
    top_n: int = TOP_N,
    profiles: dict[str, np.ndarray] | None = None,
    excluded_artists: set[str] | None = None,
    extra_artists: list[str] | None = None,
) -> list[dict]:
    """Return top_n recommended tracks.

    Scoring:
      d = Euclidean distance from track to NEAREST selected artist profile
          (or user_profile if provided)
      score = 1 / (1 + d)

    Constraints:
      - Exclude selected artists and repeated versions (same name + primary artist)
      - Max 2 tracks per artist
      - Deep cuts: boost the long tail (artists with small catalogues)

    `selected_artists` are the artists the listener picked at onboarding.
    `extra_artists` are artists they discovered by liking a track (Tame
    Impala, say) - they shape the recommendations the same way, so the
    sound they point at is part of the mix even though their own tracks
    are not repeated back. `excluded_artists` are the ones the listener
    opted out of: they neither shape the mix nor appear in it.

    Pass `profiles` to reuse an already-computed artist table; it is
    expensive and the caller usually needs it too.
    """
    cache = load_cache()
    X = get_feature_matrix()
    if profiles is None:
        profiles = artist_profiles()

    excluded = {a.lower() for a in (excluded_artists or set())}
    reference_artists = [
        artist for artist in list(selected_artists) + list(extra_artists or [])
    ]
    active_artists = [
        artist for artist in reference_artists if artist.lower() not in excluded
    ]

    # Build reference points: artist profiles + optional user profile
    refs: list[np.ndarray] = []
    ref_labels: list[str] = []
    for artist in active_artists:
        if artist in profiles:
            refs.append(profiles[artist])
            ref_labels.append(artist)
    if user_profile is not None:
        refs.append(np.asarray(user_profile, dtype=np.float64))
        ref_labels.append("your profile")
    if not refs:
        # Cold start fallback: varied energy/tempo - use dataset centroid
        refs.append(X.mean(axis=0))
        ref_labels.append("the crate as a whole")

    ref_matrix = np.stack(refs)  # shape: (k, 6)

    # Distance from each track to nearest reference
    # X: (n, 6), ref_matrix: (k, 6) -> dists: (n, k)
    dists = np.linalg.norm(X[:, None, :] - ref_matrix[None, :, :], axis=2)
    min_d = dists.min(axis=1)  # (n,)
    nearest_idx = dists.argmin(axis=1)  # which ref is nearest
    scores = 1.0 / (1.0 + min_d)

    # Build exclusion mask. Every artist that shaped the mix is hidden from
    # it: the point is to find something new, not to play the artists the
    # listener already knows. The ones they opted out of are hidden too.
    hidden = {a.lower() for a in reference_artists} | excluded
    if cache is not None:
        codes = np.asarray(cache.artist_codes)
        names = cache.artist_names
        hidden_indices = {
            index
            for index, name in enumerate(names)
            if str(name).lower() in hidden
        }
        exclude_mask = np.isin(codes, list(hidden_indices))
        if exclude_ids:
            for track_id in exclude_ids:
                row = cache.row_for_track(track_id)
                if row is not None:
                    exclude_mask[row] = True
    else:
        df = load_data()
        exclude_mask = df["primary_artist"].str.lower().isin(hidden)
        if exclude_ids:
            exclude_mask |= df["id"].isin(exclude_ids)

    # Remove repeated versions: same track name + same primary artist
    dup_mask = duplicate_mask()

    # Deep cuts: boost the long tail — tracks by artists with small catalogues
    # (the dataset's popularity column is all zeros and is not used).
    long_tail = None
    if deep_cuts:
        if cache is not None:
            counts = np.asarray(cache.artist_counts)[codes]
        else:
            df = load_data()
            counts = df["primary_artist"].map(df["primary_artist"].value_counts()).to_numpy()
        threshold = float(np.median(counts))
        long_tail = counts <= threshold
        scores = np.where(long_tail, scores * 1.5, scores)

    keep = ~(exclude_mask | dup_mask)
    candidate_rows = np.flatnonzero(keep)

    # Sort by score descending, then keep at most 2 tracks per artist.
    order = candidate_rows[np.argsort(-scores[candidate_rows], kind="stable")]

    if cache is not None:
        ordered_codes = codes[order]
        # Rank of each row within its artist, in score order. `ordered_codes`
        # is grouped by score, not by artist, so build an index from artist
        # code to the position where that artist's block starts.
        artist_count = len(cache.artist_names)
        block_start = np.full(artist_count, -1, dtype=np.int64)
        # np.unique returns the first occurrence of each value.
        unique_codes, first_positions = np.unique(ordered_codes, return_index=True)
        block_start[unique_codes] = first_positions
        rank_in_artist = np.arange(len(order)) - block_start[ordered_codes]
        selected_order = order[rank_in_artist < MAX_TRACKS_PER_ARTIST][:top_n]

        results = []
        for row in selected_order:
            entry = cache.metadata_of_row(int(row))
            entry["score"] = float(scores[row])
            entry["nearest_artist"] = ref_labels[int(nearest_idx[row])]
            if long_tail is not None:
                entry["is_deep_cut"] = bool(long_tail[row])
            results.append(entry)
        return results

    # Fallback path without the disk cache.
    df = load_data()
    columns = ["id", "name", "primary_artist", "album", "year"]
    for optional in ("artist_image_url", "album_cover_url"):
        if optional in df.columns:
            columns.append(optional)
    result = df.iloc[order][columns].copy()
    result["score"] = scores[order]
    result["nearest_artist"] = [ref_labels[i] for i in nearest_idx[order]]
    if long_tail is not None:
        result["is_deep_cut"] = long_tail[order]
    result = result.groupby("primary_artist", group_keys=False).head(MAX_TRACKS_PER_ARTIST)
    result = result.sort_values("score", ascending=False).head(top_n)
    return result.to_dict(orient="records")


def update_profile(
    current_profile: np.ndarray | None,
    liked_vector: np.ndarray,
    alpha: float = 0.3,
) -> np.ndarray:
    """Exponential moving average update: new = (1-alpha)*old + alpha*liked."""
    if current_profile is None:
        return liked_vector.copy()
    return (1 - alpha) * current_profile + alpha * liked_vector


def track_vector(track_id: str) -> np.ndarray | None:
    """Get the 6-feature vector for a single track by ID."""
    cache = load_cache()
    if cache is not None:
        return cache.vector_of_track(track_id)

    df = load_data()
    row = df[df["id"] == track_id]
    if row.empty:
        return None
    return row[FEATURES].iloc[0].to_numpy(dtype=np.float64)


def random_top10(exclude_ids: set[str] | None = None) -> list[dict]:
    """Random Top 10 for evaluation comparison."""
    cache = load_cache()
    if cache is not None:
        total = len(cache.track_ids)
        if exclude_ids:
            excluded = {
                index
                for index, track_id in enumerate(cache.track_ids)
                if str(track_id) in exclude_ids
            }
            rows = [index for index in range(total) if index not in excluded]
        else:
            rows = list(range(total))

        rng = np.random.default_rng(42)
        picked = rng.choice(len(rows), size=min(TOP_N, len(rows)), replace=False)
        return [cache.metadata_of_row(rows[int(index)]) for index in picked]

    df = load_data()
    if exclude_ids:
        df = df[~df["id"].isin(exclude_ids)]
    sample = df.sample(n=min(TOP_N, len(df)), random_state=42)
    columns = ["id", "name", "primary_artist", "album", "year"]
    for optional in ("artist_image_url", "album_cover_url"):
        if optional in df.columns:
            columns.append(optional)
    return sample[columns].to_dict(orient="records")


def precision_at_k(
    recommended_ids: list[str],
    relevant_ids: set[str],
    k: int = TOP_N,
) -> float:
    """Precision@k: fraction of top-k recommendations that are relevant."""
    if k == 0:
        return 0.0
    top_k = recommended_ids[:k]
    hits = sum(1 for tid in top_k if tid in relevant_ids)
    return hits / k
