"""Mood presets and starter-artist selection."""

import numpy as np

from .data import FEATURES

MOOD_PROFILES: dict[str, dict[str, float]] = {
    "calm": {
        "energy": 0.28, "acousticness": 0.62, "instrumentalness": 0.30,
        "valence": 0.45, "danceability": 0.36, "tempo_norm": 0.42,
    },
    "energetic": {
        "energy": 0.86, "danceability": 0.78, "acousticness": 0.12,
        "instrumentalness": 0.08, "valence": 0.72, "tempo_norm": 0.72,
    },
    "melancholy": {
        "energy": 0.32, "valence": 0.20, "acousticness": 0.55,
        "instrumentalness": 0.34, "danceability": 0.34, "tempo_norm": 0.44,
    },
    "focused": {
        "energy": 0.44, "instrumentalness": 0.62, "danceability": 0.40,
        "acousticness": 0.30, "valence": 0.42, "tempo_norm": 0.52,
    },
    "warm": {
        "energy": 0.56, "valence": 0.74, "acousticness": 0.44,
        "instrumentalness": 0.18, "danceability": 0.58, "tempo_norm": 0.54,
    },
    "night": {
        "energy": 0.62, "danceability": 0.66, "instrumentalness": 0.42,
        "acousticness": 0.18, "valence": 0.44, "tempo_norm": 0.64,
    },
}


# Credits that are not artists — compilations, soundtracks, unknown buckets.
# They dominate the catalogue by track count and must never reach a listener.
NON_ARTIST_CREDITS = {
    "various artists",
    "various",
    "original soundtrack",
    "original motion picture soundtrack",
    "soundtrack",
    "compilation",
    "unknown",
    "unknown artist",
    "ensemble",
    "orchestra",
    "original cast",
}

# A listener should only be offered artists with a real catalogue presence.
# 80 tracks keeps roughly the best-known 1.5k names in the dataset.
MIN_PRESET_TRACKS = 80

# The pool a preset draws from: the most-recorded names in the catalogue.
PRESET_POOL_SIZE = 800

# Names a newcomer is likely to recognise, across genres. Ranking the
# catalogue by track count alone hands every calm or focused listener five
# classical composers, because their catalogues are by far the largest. So
# presets draw from this list first; which of these names a mood suggests is
# still decided by their real audio profiles (filter, then distance to the
# mood vector). Only names present in the dataset with 8+ tracks are listed.
FAMILIAR_ARTISTS = (
    "Bon Iver", "Jack Johnson", "Sade", "Adele", "Coldplay", "Radiohead", "Moby",
    "Air", "Zero 7", "Max Richter", "Yann Tiersen", "Hans Zimmer", "Brian Eno",
    "Sigur Rós", "Mogwai", "Daft Punk", "The Prodigy", "Calvin Harris",
    "David Guetta", "Kygo", "Justice", "Depeche Mode", "New Order", "The Cure",
    "The Smiths", "U2", "Led Zeppelin", "Pink Floyd", "AC/DC", "Metallica",
    "Black Sabbath", "Nirvana", "Pearl Jam", "Foo Fighters",
    "Red Hot Chili Peppers", "Rage Against The Machine", "Linkin Park",
    "Green Day", "The Strokes", "Arctic Monkeys", "The White Stripes", "Muse",
    "Arcade Fire", "The Black Keys", "Kings of Leon", "Fleetwood Mac", "Eagles",
    "Bob Dylan", "Leonard Cohen", "Johnny Cash", "Simon & Garfunkel",
    "Neil Young", "Bruce Springsteen", "David Bowie", "Billy Joel",
    "Stevie Wonder", "Marvin Gaye", "Aretha Franklin", "Otis Redding",
    "Ray Charles", "Michael Jackson", "Prince", "Madonna", "Whitney Houston",
    "Beyoncé", "Bruno Mars", "Ed Sheeran", "John Legend", "Alicia Keys",
    "Outkast", "Nas", "A Tribe Called Quest", "Gorillaz", "Miles Davis",
    "Bill Evans", "Chet Baker", "Ella Fitzgerald", "Louis Armstrong",
    "Billie Holiday", "Frank Sinatra", "Nina Simone", "Bob Marley & The Wailers",
    "Shakira", "Elvis Presley", "Dolly Parton", "Willie Nelson",
    "Johann Sebastian Bach", "Frédéric Chopin", "Erik Satie", "Claude Debussy",
)


def _mood_filter(table):
    """Rule-based filters per mood.

    Searching by distance to a guessed vector always surfaces the most niche
    act that happens to sit there. Filtering the well-known pool by the
    dimensions a mood actually describes keeps the suggestions recognisable.
    """
    return {
        "calm": (table["energy"] < 0.5)
        & (table["tempo_norm"] < 0.58)
        & (table["acousticness"] > 0.2),
        "energetic": (table["energy"] > 0.68) & (table["danceability"] > 0.48),
        "melancholy": (table["valence"] < 0.35) & (table["energy"] < 0.62),
        "focused": (table["instrumentalness"] > 0.3) & (table["energy"] < 0.7),
        "warm": (table["valence"] > 0.58) & (table["energy"] > 0.32),
        "night": (table["energy"] > 0.45)
        & (table["energy"] < 0.8)
        & (table["tempo_norm"] > 0.45)
        & (table["tempo_norm"] < 0.76),
    }


def artist_table(df):
    """Artist name -> mean profile + track count, cached on the frame."""
    cached = df.attrs.get("_artist_cache")
    if cached is not None:
        return cached
    grouped = df.groupby("primary_artist")
    table = grouped[FEATURES].mean()
    table["track_count"] = grouped.size()
    table = table[table["track_count"] >= 8]
    table = table[~table.index.str.lower().isin(NON_ARTIST_CREDITS)]
    df.attrs["_artist_cache"] = table
    return table


def _familiar_preset(table, kind: str, limit: int) -> list[str]:
    """Starter artists from the familiar list, chosen by their audio profile."""
    familiar = table.loc[[name for name in FAMILIAR_ARTISTS if name in table.index]]
    if len(familiar) < limit:
        return []

    if kind == "surprise":
        # One artist per energy band, from the quietest to the loudest; in
        # each band the one sitting nearest the band's middle.
        by_energy = familiar.sort_values("energy")
        edges = np.linspace(0, len(by_energy), limit + 1).astype(int)
        picked = []
        for i in range(limit):
            chunk = by_energy.iloc[edges[i]:edges[i + 1]]
            if not chunk.empty:
                middle = chunk["energy"].median()
                picked.append((chunk["energy"] - middle).abs().idxmin())
        return picked

    filters = _mood_filter(familiar)
    if kind not in filters:
        return []
    matches = familiar[filters[kind]]
    if len(matches) < limit:
        return []
    target = np.array([MOOD_PROFILES[kind][feature] for feature in FEATURES])
    distance = np.linalg.norm(matches[FEATURES].to_numpy() - target, axis=1)
    return list(matches.index[np.argsort(distance, kind="stable")][:limit])


def preset_artists(df, kind: str, limit: int = 5) -> list[str]:
    """Pick starter artists for a preset or mood.

    Presets only surface artists with a real catalogue presence: a listener
    should never be offered a name they have never heard of. The familiar
    list is tried first; the catalogue-wide pool is the fallback.
    """
    table = artist_table(df)
    if table.empty:
        return []

    familiar = _familiar_preset(table, kind, limit)
    if familiar:
        return familiar

    # Only artists with enough tracks to be recognisable
    known = table[table["track_count"] >= MIN_PRESET_TRACKS]
    if not known.empty:
        table = known

    # The well-known pool, ordered by how much of the catalogue they hold
    pool = table.sort_values("track_count", ascending=False).head(PRESET_POOL_SIZE)
    if pool.empty:
        pool = table.sort_values("track_count", ascending=False)

    if kind == "surprise":
        # One artist from each energy band, the best-known one inside it
        by_energy = pool.sort_values("energy")
        picked = []
        edges = np.linspace(0, len(by_energy), min(limit, len(by_energy)) + 1).astype(int)
        for i in range(len(edges) - 1):
            chunk = by_energy.iloc[edges[i]:edges[i + 1]]
            if not chunk.empty:
                best = chunk.sort_values("track_count", ascending=False).iloc[0]
                picked.append(best.name)
        return picked

    filters = _mood_filter(pool)
    if kind not in filters:
        return []

    matches = pool[filters[kind]]
    if matches.empty:
        # Relax: keep only the mood's defining dimension
        primary = {
            "calm": "energy",
            "energetic": "energy",
            "melancholy": "valence",
            "focused": "instrumentalness",
            "warm": "valence",
            "night": "tempo_norm",
        }[kind]
        column = pool[primary]
        if kind in ("energetic", "night"):
            matches = pool[column > column.median()]
        else:
            matches = pool[column < column.median()]
    if matches.empty:
        matches = pool

    return list(
        matches.sort_values("track_count", ascending=False).head(limit).index
    )
