"""Core recommendation engine: content-based filtering on 6 audio features.

The dataset is 1.2M rows, and the work this engine does — parse artists,
group them, count their tracks, find repeated versions — does not depend on
the request. Those steps live in `services/data.py` and are precomputed into
`dataset/cache/` by `scripts/build_cache.py`, so a request is mostly NumPy
arithmetic over the cached arrays.

Pseudocode of one request:

    refs  = profiles of the active (picked, not opted-out) artists
            + the vectors of the most recently liked tracks
            + the listener's own vector, once feedback has moved it
    if refs is empty: return a spread across the energy range  (cold start)

    for every track t:
        d(t)     = min over refs r of ||t - r||          (Euclidean, 6-D)
        score(t) = 1 / (1 + d(t))
    drop: tracks by picked, liked-from and opted-out artists, disliked and
          already-liked tracks, repeated versions of a song
    deep cuts: keep only long-tail artists (small catalogues)
    sort by score, keep at most 2 tracks per artist
    share the ten slots fairly between refs (round robin by rank)
    exploring (passed 3+, liked nothing): 3 slots probe other moods, rotating
    explain each pick with the features closest to its nearest ref
"""

from __future__ import annotations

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

# How far the listener's vector must move away from its starting point
# before it counts as a reference of its own. Before any feedback it is
# just the mean of the picked artists and adds nothing they do not.
PROFILE_MOVED_EPSILON = 1e-6

# A feature "matches" when the track is this close to the reference on it.
MATCH_TOLERANCE = 0.1

# Only the most recent likes steer the mix, so it follows where taste is going.
MAX_LIKED_REFERENCES = 10

# A listener who keeps passing and has liked nothing is telling us the
# references are wrong. Some slots then go to sounds far from all of them.
EXPLORE_AFTER_PASSES = 3
EXPLORATION_SLOTS = 3
EXPLORE_LABEL = "something different"

PROFILE_LABEL = "your profile"
VARIETY_LABEL = "a spread across the catalogue"

FEATURE_LABELS = {
    "danceability": "danceability",
    "energy": "energy",
    "acousticness": "acousticness",
    "instrumentalness": "instrumentalness",
    "valence": "valence",
    "tempo_norm": "tempo",
}

_feature_means: np.ndarray | None = None


# ---------------------------------------------------------------------------
# Pure helpers (unit-tested without the dataset)
# ---------------------------------------------------------------------------


def reference_points(
    active_artists: list[str],
    profiles: dict[str, np.ndarray],
    user_profile: np.ndarray | None,
    base_profile: np.ndarray | None,
    liked_tracks: list[tuple[str, np.ndarray]] | None = None,
) -> tuple[list[np.ndarray], list[str], list[str]]:
    """The points in feature space a recommendation may sit close to.

    Returns the points, a label for each, and its kind ("artist", "liked",
    "profile"). Every active artist with a profile is one point. Each liked
    track is a point of its own — the track itself, not its artist's whole
    catalogue: one rock song from a folk singer says nothing about the rest
    of their records. The listener's own vector joins when there is nothing
    else to go on (a mood-seeded newcomer) or once likes have moved it.
    """
    refs: list[np.ndarray] = []
    labels: list[str] = []
    kinds: list[str] = []
    for artist in active_artists:
        if artist in profiles and artist not in labels:
            refs.append(np.asarray(profiles[artist], dtype=np.float64))
            labels.append(artist)
            kinds.append("artist")

    for label, vector in (liked_tracks or [])[:MAX_LIKED_REFERENCES]:
        if vector is not None and label not in labels:
            refs.append(np.asarray(vector, dtype=np.float64))
            labels.append(label)
            kinds.append("liked")

    if user_profile is not None:
        vector = np.asarray(user_profile, dtype=np.float64)
        moved = base_profile is not None and (
            float(np.linalg.norm(vector - np.asarray(base_profile, dtype=np.float64)))
            > PROFILE_MOVED_EPSILON
        )
        if not refs or moved:
            refs.append(vector)
            labels.append(PROFILE_LABEL)
            kinds.append("profile")
    return refs, labels, kinds


def cap_per_artist(order: np.ndarray, codes: np.ndarray, limit: int) -> np.ndarray:
    """Keep at most `limit` rows per artist, preserving the given order."""
    if len(order) == 0:
        return order
    ordered_codes = codes[order]
    # Stable sort by artist keeps score order inside each artist block.
    by_artist = np.argsort(ordered_codes, kind="stable")
    sorted_codes = ordered_codes[by_artist]
    block_start = np.r_[0, np.flatnonzero(sorted_codes[1:] != sorted_codes[:-1]) + 1]
    block_ids = np.repeat(
        np.arange(len(block_start)), np.diff(np.r_[block_start, len(sorted_codes)])
    )
    rank = np.arange(len(sorted_codes)) - block_start[block_ids]
    keep = np.zeros(len(order), dtype=bool)
    keep[by_artist[rank < limit]] = True
    return order[keep]


def allocate_fairly(order: np.ndarray, nearest: np.ndarray, ref_count: int, top_n: int) -> np.ndarray:
    """Pick `top_n` rows so every reference gets its share of the list.

    Ranking purely by score lets one reference take the whole list when its
    neighbourhood happens to be dense (a rock artist next to a jazz singer:
    every slot goes to rock). Instead the references take turns: each one's
    best track first, then each one's second best, and so on. Inside a turn
    — and in the final list — higher scores still come first.

    `order` is sorted by score, best first; `nearest[row]` is the index of
    the reference closest to that row.
    """
    if ref_count <= 1 or len(order) == 0:
        return order[:top_n]

    nearest_in_order = nearest[order]
    turns: list[tuple[int, int]] = []  # (turn, position in order)
    for ref in range(ref_count):
        positions = np.flatnonzero(nearest_in_order == ref)[:top_n]
        turns.extend((turn, int(pos)) for turn, pos in enumerate(positions))
    turns.sort()
    chosen = sorted(pos for _, pos in turns[:top_n])

    if len(chosen) < top_n:
        # Some references ran out of candidates: fill from the overall order.
        taken = set(chosen)
        for pos in range(len(order)):
            if len(chosen) >= top_n:
                break
            if pos not in taken:
                chosen.append(pos)
        chosen.sort()
    return order[np.asarray(chosen, dtype=np.int64)]


def matching_features(
    track: np.ndarray,
    reference: np.ndarray,
    means: np.ndarray,
    limit: int = 2,
) -> list[dict]:
    """The features that best explain why a track sits near a reference.

    A feature explains the match when the track is close to the reference
    on it, and it explains it *well* when the reference is far from the
    catalogue average there — "acousticness 0.91 vs 0.88" says more about
    Norah Jones than "instrumentalness 0.00 vs 0.00" does.
    """
    track = np.asarray(track, dtype=np.float64)
    reference = np.asarray(reference, dtype=np.float64)
    gap = np.abs(track - reference)
    character = np.abs(reference - means)
    close = gap <= MATCH_TOLERANCE

    ranked = sorted(
        range(len(FEATURES)),
        key=lambda i: (0, -character[i]) if close[i] else (1, gap[i]),
    )
    result = []
    for index in ranked[:limit]:
        name = FEATURES[index]
        result.append(
            {
                "feature": FEATURE_LABELS[name],
                "track": round(float(track[index]), 3),
                "reference": round(float(reference[index]), 3),
            }
        )
    return result


def exploration_targets(
    refs: list[np.ndarray],
    means: np.ndarray,
    count: int = EXPLORATION_SLOTS,
    round_number: int = 1,
) -> list[np.ndarray]:
    """Points in feature space to probe when the references keep missing.

    Candidates are the corners of the energy x valence x danceability cube
    (each at 0.25 or 0.75, the other features at the catalogue mean): eight
    clearly different moods, ordered from the farthest from any reference to
    the nearest. Exploration round 1 takes the first `count`, round 2 the
    next `count`, and so on, wrapping around — a listener who keeps passing
    is walked through every mood rather than shown the same three again.
    """
    energy, valence, dance = (FEATURES.index(n) for n in ("energy", "valence", "danceability"))
    corners = []
    for e in (0.25, 0.75):
        for v in (0.25, 0.75):
            for d in (0.25, 0.75):
                point = np.asarray(means, dtype=np.float64).copy()
                point[energy], point[valence], point[dance] = e, v, d
                corners.append(point)
    ref_matrix = np.stack([np.asarray(r, dtype=np.float64) for r in refs]) if refs else None
    if ref_matrix is None:
        order = np.arange(len(corners))
    else:
        gaps = [float(np.min(np.linalg.norm(ref_matrix - corner, axis=1))) for corner in corners]
        order = np.argsort(gaps, kind="stable")[::-1]
    start = (max(round_number, 1) - 1) * count
    return [corners[order[(start + i) % len(corners)]] for i in range(count)]


def describe_match(
    nearest: str, features: list[dict], similarity: float, kind: str = "artist"
) -> str:
    """One readable line: who the track is close to, and on what."""
    parts = []
    for item in features:
        if item["feature"] == "tempo":
            parts.append(
                f"tempo {item['track'] * 250:.0f} vs {item['reference'] * 250:.0f} BPM"
            )
        else:
            parts.append(f"{item['feature']} {item['track']:.2f} vs {item['reference']:.2f}")
    detail = ", ".join(parts)

    if nearest == VARIETY_LABEL:
        head = "A starting point from across the catalogue"
    elif kind == "explore":
        head = "Something different to try"
    elif nearest == PROFILE_LABEL:
        head = "Close to the taste your likes have shaped"
    elif kind == "liked":
        head = f"Because you liked {nearest}"
    else:
        head = f"Close to {nearest}"
    return f"{head}: {detail} · {similarity:.0%} match" if detail else f"{head} · {similarity:.0%} match"


# ---------------------------------------------------------------------------
# Catalogue-backed recommendation
# ---------------------------------------------------------------------------


def feature_means() -> np.ndarray:
    """Catalogue-wide mean of each feature, computed once."""
    global _feature_means
    if _feature_means is None:
        _feature_means = get_feature_matrix().mean(axis=0)
    return _feature_means


def _artist_columns() -> tuple[np.ndarray, list[str], np.ndarray]:
    """Per-row artist codes, artist names, and tracks per artist."""
    cache = load_cache()
    if cache is not None:
        return (
            np.asarray(cache.artist_codes),
            [str(name) for name in cache.artist_names],
            np.asarray(cache.artist_counts),
        )
    df = load_data()
    import pandas as pd  # noqa: PLC0415

    codes, names = pd.factorize(df["primary_artist"], sort=False)
    counts = np.bincount(codes, minlength=len(names))
    return codes.astype(np.int64), [str(name) for name in names], counts


def long_tail_threshold(codes: np.ndarray, counts: np.ndarray) -> float:
    """Catalogue size at or below which an artist counts as long tail.

    It is the median catalogue size *as seen by a track*: half of all
    tracks belong to artists at or below it. The dataset has no popularity
    column, so catalogue size is the only familiarity signal it carries.
    """
    return float(np.median(counts[codes]))


def _metadata(row: int) -> dict:
    cache = load_cache()
    if cache is not None:
        return cache.metadata_of_row(row)
    df = load_data()
    record = df.iloc[row]
    return {
        "id": str(record["id"]),
        "name": str(record["name"]),
        "primary_artist": str(record["primary_artist"]),
        "album": str(record.get("album", "")),
        "year": record.get("year"),
    }


def _row_of_track(track_id: str) -> int | None:
    cache = load_cache()
    if cache is not None:
        return cache.row_for_track(track_id)
    df = load_data()
    hits = np.flatnonzero(df["id"].to_numpy() == track_id)
    return int(hits[0]) if len(hits) else None


def candidate_mask(
    hidden_artists: set[str],
    exclude_ids: set[str] | None,
    names: list[str],
    codes: np.ndarray,
) -> np.ndarray:
    """Rows that may be recommended at all."""
    hidden = {a.lower() for a in hidden_artists}
    hidden_codes = [index for index, name in enumerate(names) if name.lower() in hidden]
    exclude = np.isin(codes, hidden_codes) if hidden_codes else np.zeros(len(codes), dtype=bool)
    for track_id in exclude_ids or ():
        row = _row_of_track(track_id)
        if row is not None:
            exclude[row] = True
    return ~(exclude | duplicate_mask())


def _recognisable(
    keep: np.ndarray, codes: np.ndarray, names: list[str], counts: np.ndarray
) -> np.ndarray:
    """Candidates by artists with a real catalogue presence (not compilations)."""
    from .presets import MIN_PRESET_TRACKS, NON_ARTIST_CREDITS  # noqa: PLC0415

    known_codes = np.flatnonzero(
        (counts >= MIN_PRESET_TRACKS)
        & ~np.isin(np.char.lower(np.asarray(names, dtype=str)), list(NON_ARTIST_CREDITS))
    )
    pool = keep & np.isin(codes, known_codes)
    return pool if pool.any() else keep


def _nearest_rows(
    X: np.ndarray, pool: np.ndarray, codes: np.ndarray, targets: list[np.ndarray],
    taken_artists: set[int],
) -> list[tuple[int, float]]:
    """For each target, the closest pool row by an artist not used yet."""
    rows = np.flatnonzero(pool)
    picked = []
    for target in targets:
        dists = np.linalg.norm(X[rows] - target, axis=1)
        for position in np.argsort(dists, kind="stable")[:500]:
            row = int(rows[position])
            if int(codes[row]) not in taken_artists:
                taken_artists.add(int(codes[row]))
                picked.append((row, 1.0 / (1.0 + float(dists[position]))))
                break
    return picked


def _variety_rows(
    X: np.ndarray,
    keep: np.ndarray,
    codes: np.ndarray,
    names: list[str],
    counts: np.ndarray,
    top_n: int,
) -> list[tuple[int, float]]:
    """Cold start with nothing to go on: one track per energy band.

    The listener told us nothing, so the list should not guess a taste —
    it spans the energy range from quiet to loud, alternating slow and
    fast tempos, and draws from recognisable artists so the first reaction
    is about the sound, not about never having heard of anyone.
    """
    pool = _recognisable(keep, codes, names, counts)

    energy = X[:, FEATURES.index("energy")]
    tempo_index = FEATURES.index("tempo_norm")
    edges = np.linspace(0.0, 1.0, top_n + 1)
    # Low, high, low ... so neighbouring bands do not share a tempo.
    tempo_targets = np.where(np.arange(top_n) % 2 == 0, 0.38, 0.62)

    picked: list[tuple[int, float]] = []
    used_artists: set[int] = set()
    for band in range(top_n):
        upper = energy <= edges[band + 1] if band == top_n - 1 else energy < edges[band + 1]
        rows = np.flatnonzero(pool & (energy >= edges[band]) & upper)
        if len(rows) == 0:
            continue
        target = X[rows].mean(axis=0)
        target[tempo_index] = tempo_targets[band]
        dists = np.linalg.norm(X[rows] - target, axis=1)
        for position in np.argsort(dists, kind="stable"):
            row = int(rows[position])
            if int(codes[row]) not in used_artists:
                used_artists.add(int(codes[row]))
                picked.append((row, 1.0 / (1.0 + float(dists[position]))))
                break
    return picked


def recommend(
    selected_artists: list[str],
    user_profile: np.ndarray | None = None,
    deep_cuts: bool = False,
    exclude_ids: set[str] | None = None,
    top_n: int = TOP_N,
    profiles: dict[str, np.ndarray] | None = None,
    excluded_artists: set[str] | None = None,
    known_artists: list[str] | None = None,
    base_profile: np.ndarray | None = None,
    fair_share: bool = True,
    liked_tracks: list[tuple[str, np.ndarray]] | None = None,
    explore: int = 0,
) -> list[dict]:
    """Return top_n recommended tracks, each with its reason.

    `selected_artists` are the artists the listener picked at onboarding.
    `liked_tracks` are (label, vector) pairs for the listener's most recent
    likes, newest first: each liked track steers the mix by its own sound.
    `known_artists` are the artists behind those likes; the listener knows
    them now, so their tracks are not suggested again.
    `excluded_artists` are the ones the listener opted out of: they neither
    shape the mix nor appear in it. `base_profile` is where the listener's
    vector started, so the engine can tell whether feedback has moved it.
    `fair_share=False` ranks purely by score (kept to show the difference).
    `explore` is the exploration round from `exploration_round` (0 = off):
    it gives a few slots to other moods, a different set each round.
    """
    X = get_feature_matrix()
    if profiles is None:
        profiles = artist_profiles()
    codes, names, counts = _artist_columns()

    excluded = {a.lower() for a in (excluded_artists or set())}
    active_artists = [a for a in selected_artists if a.lower() not in excluded]

    refs, labels, kinds = reference_points(
        active_artists, profiles, user_profile, base_profile, liked_tracks
    )

    # The artists the listener picked or found through a like are hidden:
    # the point is to find something new, not to play artists they already
    # know. The ones they opted out of are hidden too.
    known = list(selected_artists) + list(known_artists or [])
    keep = candidate_mask({a.lower() for a in known} | excluded, exclude_ids, names, codes)

    long_tail = None
    if deep_cuts:
        # Deep cuts keeps only the long tail: artists with small catalogues.
        long_tail = counts[codes] <= long_tail_threshold(codes, counts)
        keep = keep & long_tail

    means = feature_means()

    if not refs:
        results = []
        for row, similarity in _variety_rows(X, keep, codes, names, counts, top_n):
            entry = _metadata(row)
            entry["score"] = similarity
            entry["nearest_artist"] = VARIETY_LABEL
            energy = float(X[row][FEATURES.index("energy")])
            tempo = float(X[row][FEATURES.index("tempo_norm")])
            entry["match_features"] = [
                {"feature": "energy", "track": round(energy, 3), "reference": None},
                {"feature": "tempo", "track": round(tempo, 3), "reference": None},
            ]
            entry["reason"] = (
                f"A starting point from across the catalogue: energy {energy:.2f}, "
                f"tempo {tempo * 250:.0f} BPM. Like what fits to steer the mix"
            )
            if long_tail is not None:
                entry["is_deep_cut"] = bool(long_tail[row])
            results.append(entry)
        return results

    ref_matrix = np.stack(refs)  # (k, 6)
    # Distance from each track to each reference, then to the nearest one.
    # One reference at a time: broadcasting all of them at once would build
    # an (n, k, 6) array, over a gigabyte for twenty references.
    dists = np.empty((len(X), len(refs)), dtype=np.float64)
    for index, ref in enumerate(ref_matrix):
        dists[:, index] = np.linalg.norm(X - ref, axis=1)
    nearest = dists.argmin(axis=1)
    scores = 1.0 / (1.0 + dists.min(axis=1))

    candidates = np.flatnonzero(keep)
    order = candidates[np.argsort(-scores[candidates], kind="stable")]
    order = cap_per_artist(order, codes, MAX_TRACKS_PER_ARTIST)
    explore_rows: list[tuple[int, float]] = []
    if explore:
        taken = set()
        targets = exploration_targets(refs, means, round_number=explore)
        explore_rows = _nearest_rows(X, _recognisable(keep, codes, names, counts), codes, targets, taken)
        explored = {row for row, _ in explore_rows}
        order = order[~np.isin(codes[order], list(taken)) & ~np.isin(order, list(explored))]
    chosen = allocate_fairly(
        order, nearest, len(refs) if fair_share else 1, top_n - len(explore_rows)
    )

    results = []
    for row in chosen:
        row = int(row)
        ref_index = int(nearest[row])
        label = labels[ref_index]
        features = matching_features(X[row], ref_matrix[ref_index], means)
        entry = _metadata(row)
        entry["score"] = float(scores[row])
        entry["nearest_artist"] = label
        entry["reference_kind"] = kinds[ref_index]
        entry["match_features"] = features
        entry["reason"] = describe_match(label, features, float(scores[row]), kinds[ref_index])
        if long_tail is not None:
            entry["is_deep_cut"] = bool(long_tail[row])
        results.append(entry)

    for row, similarity in explore_rows:
        features = [
            {"feature": FEATURE_LABELS[name], "track": round(float(X[row][FEATURES.index(name)]), 3),
             "reference": None}
            for name in ("energy", "valence")
        ]
        entry = _metadata(row)
        entry["score"] = similarity
        entry["nearest_artist"] = EXPLORE_LABEL
        entry["reference_kind"] = "explore"
        entry["match_features"] = features
        entry["reason"] = (
            f"Something different to try: energy {features[0]['track']:.2f}, "
            f"valence {features[1]['track']:.2f}. You passed on the picks so far"
        )
        if long_tail is not None:
            entry["is_deep_cut"] = bool(long_tail[row])
        results.append(entry)
    return results


def exploration_round(liked_count: int, passed_count: int) -> int:
    """Which exploration round the listener is in; 0 when not exploring.

    Exploration starts once the listener has passed on three tracks without
    liking any, and moves to the next set of moods every three passes.
    """
    if liked_count or passed_count < EXPLORE_AFTER_PASSES:
        return 0
    return passed_count // EXPLORE_AFTER_PASSES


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


def random_tracks(
    hidden_artists: set[str] | None = None,
    exclude_ids: set[str] | None = None,
    top_n: int = TOP_N,
    rng: np.random.Generator | None = None,
) -> list[dict]:
    """A random Top N: the baseline the personalised list is compared with.

    It draws from the same candidate pool as `recommend` — no picked
    artists, no repeated versions, nothing already rated — so the only
    difference between the two lists is the scoring.
    """
    codes, names, _ = _artist_columns()
    keep = candidate_mask(hidden_artists or set(), exclude_ids, names, codes)
    pool = np.flatnonzero(keep)
    rng = rng or np.random.default_rng()
    rows = rng.choice(pool, size=min(top_n, len(pool)), replace=False)
    return [_metadata(int(row)) for row in rows]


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

