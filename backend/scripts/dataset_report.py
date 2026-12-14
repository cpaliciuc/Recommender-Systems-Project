"""What the catalogue looks like, and the special cases the pipeline handles.

    python backend/scripts/dataset_report.py

Reads the raw CSV (to count what cleaning removes) and the built cache.
Output is in Romanian, for the presentation.

Source: Kaggle "Spotify 1.2M+ Songs" by Rodolfo Figueroa
        https://www.kaggle.com/datasets/rodolfofigueroa/spotify-12m-songs
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.services.data import (  # noqa: E402
    DATASET_PATH,
    FEATURES,
    base_title,
    load_cache,
)
from backend.app.services.presets import NON_ARTIST_CREDITS  # noqa: E402
from backend.app.services.recommender import long_tail_threshold  # noqa: E402

RAW_FEATURES = ["danceability", "energy", "acousticness", "instrumentalness", "valence", "tempo"]
EXAMPLES = [
    ("Testify", "Rage Against The Machine"),
    ("Guerrilla Radio", "Rage Against The Machine"),
    ("One Step Closer", "Linkin Park"),
    ("Come Away With Me", "Norah Jones"),
]


def section(text: str) -> None:
    print(f"\n--- {text} " + "-" * max(0, 70 - len(text)))


def main() -> int:
    if not DATASET_PATH.exists():
        print(f"Lipsește {DATASET_PATH}; rulează backend/scripts/fetch_dataset.py")
        return 1
    cache = load_cache()
    if cache is None:
        print("Cache-ul lipsește: rulează backend/scripts/build_cache.py")
        return 1

    raw = pd.read_csv(DATASET_PATH, low_memory=False)

    section("Dataset")
    print("Spotify 1.2M+ Songs — Rodolfo Figueroa (Kaggle), tracks_features.csv")
    print(f"Rânduri în CSV: {len(raw):,}   coloane: {len(raw.columns)}")
    print(f"Folosite în scor: {', '.join(RAW_FEATURES)} (tempo → min(tempo, 250) / 250)")
    print(f"Coloană `popularity`: {'există' if 'popularity' in raw.columns else 'NU există în acest CSV'}")

    section("Curățare")
    key = ["id", "name", "artists", *RAW_FEATURES]
    missing = raw[key].isna().any(axis=1)
    print(f"Rânduri cu valori lipsă (eliminate): {int(missing.sum())}")
    print(f"ID-uri duplicate (eliminate): {int(raw['id'].duplicated().sum())}")
    print(f"Rămân în catalog: {len(cache.track_ids):,} piese, {len(cache.artist_names):,} artiști")

    section("Cazuri particulare")
    zero_tempo = raw[raw["tempo"] == 0]
    detected = raw.loc[raw["tempo"] > 0, "tempo"].median()
    print(f"1. Tempo 0 BPM (beat nedetectat): {len(zero_tempo):,} piese.")
    print(f"   Le tratăm ca valoare lipsă și le dăm mediana tempoului detectat ({detected:.1f} BPM).")
    sample = zero_tempo.iloc[0]
    print(f"   Ex.: „{sample['name']}” — {sample['artists']}, energie {sample['energy']:.2f}")

    print(f"2. Tempo maxim în date: {raw['tempo'].max():.1f} BPM — plafonul de 250 nu taie nimic,"
          " dar protejează scala 0–1.")

    multi = raw["artists"].astype(str).str.count("', '") > 0
    sample = raw[multi].iloc[0]
    print(f"3. Piese cu mai mulți artiști: {int(multi.sum()):,}. Primul artist din listă e cel principal.")
    print(f"   Ex.: „{sample['name']}” — {sample['artists']}")

    names = np.asarray(cache.artist_names, dtype=str)
    counts = np.asarray(cache.artist_counts)
    credits = [(n, int(c)) for n, c in zip(names, counts) if n.lower() in NON_ARTIST_CREDITS]
    credits.sort(key=lambda item: -item[1])
    print("4. Credite care nu sunt artiști (excluse din preseturi): "
          + ", ".join(f"{n} ({c})" for n, c in credits[:4]))

    dup = np.asarray(cache.duplicate_mask)
    track_names = pd.Series(cache.track_names.astype(str))
    hidden_examples = track_names[dup].head(400)
    example = next(
        (t for t in hidden_examples if base_title(t) != t.lower().strip()), hidden_examples.iloc[0]
    )
    print(f"5. Versiuni repetate ale aceleiași piese (Live, Remastered, Mono…): {int(dup.sum()):,} ascunse.")
    print(f"   Ex.: „{example}” → aceeași piesă ca „{base_title(example)}”")

    year_zero = int((raw["year"] == 0).sum())
    print(f"6. An de lansare 0: {year_zero} piese (doar afișare, nu intră în scor).")

    section("Distribuția catalogului (long tail)")
    codes = np.asarray(cache.artist_codes)
    top = np.argsort(-counts)[:5]
    print("Cei mai prezenți artiști: " + ", ".join(f"{names[i]} ({counts[i]})" for i in top))
    threshold = long_tail_threshold(codes, counts)
    print(f"Mediana catalogului per artist: {np.median(counts):.0f} piese;"
          f" mediana văzută de o piesă: {threshold:.0f} piese.")
    print(f"Long tail = artiști cu ≤ {threshold:.0f} piese: {np.mean(counts <= threshold):.1%} dintre artiști,"
          f" {np.mean(counts[codes] <= threshold):.1%} dintre piese.")

    section("Exemple din date (valori reale)")
    header = f"{'piesă / artist':<44}" + "".join(f"{f[:7]:>9}" for f in RAW_FEATURES)
    print(header)
    for name, artist in EXAMPLES:
        rows = raw[(raw["name"] == name) & raw["artists"].str.contains(artist, regex=False)]
        if rows.empty:
            continue
        row = rows.iloc[0]
        values = "".join(f"{row[f]:>9.3f}" for f in RAW_FEATURES)
        print(f"{name + ' — ' + artist:<44}{values}")

    section("Profiluri de artist (media pieselor, scala 0–1)")
    for artist in ("Rage Against The Machine", "Norah Jones", "Linkin Park"):
        profile = cache.profile_of(artist)
        if profile is not None:
            values = "  ".join(f"{f[:6]} {v:.2f}" for f, v in zip(FEATURES, profile))
            print(f"{artist:<26} ({cache.track_count_of(artist)} piese)  {values}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
