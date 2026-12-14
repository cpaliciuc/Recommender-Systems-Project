"""Three prepared scenarios for the live demo, run straight on the catalogue.

    python backend/scripts/demo_scenarios.py            # all three
    python backend/scripts/demo_scenarios.py 2          # only scenario 2

It needs only the dataset (no Supabase, no server): it calls the same
recommender the API calls and applies feedback with the same update rule,
so what it prints is what the app does. Output is in Romanian, for the
presentation.

  1. Utilizator nou / cold start: no artists at all, then a mood at signup.
  2. Evoluția recomandărilor: a rock listener likes acoustic tracks.
  3. Mai mulți artiști + long tail: fair share between artists, Deep Cuts.
"""

from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.services.data import (  # noqa: E402
    FEATURES,
    artist_profiles,
    load_cache,
    load_data,
)
from backend.app.services.presets import MOOD_PROFILES, preset_artists  # noqa: E402
from backend.app.services.recommender import (  # noqa: E402
    _artist_columns,
    long_tail_threshold,
    recommend,
    track_vector,
    update_profile,
)

SHORT = ["dance", "energy", "acoust", "instr", "valence", "tempo"]


def title(text: str) -> None:
    print("\n" + "=" * 78)
    print(text)
    print("=" * 78)


def vector_line(label: str, vector) -> None:
    values = "  ".join(f"{name} {value:.2f}" for name, value in zip(SHORT, vector))
    print(f"  {label:<18} {values}")


def show(recs: list[dict], reason: bool = True) -> None:
    for rank, rec in enumerate(recs, 1):
        line = f"  {rank:>2}. {rec['score']:.3f}  {rec['name'][:32]:<32} {rec['primary_artist'][:22]:<22}"
        if reason:
            line += f"  ← {rec['nearest_artist']}"
        print(line)
    counts = Counter(rec["nearest_artist"] for rec in recs)
    print("      referințe: " + ", ".join(f"{name} ×{n}" for name, n in counts.items()))


def scenario_cold_start(profiles) -> None:
    title("SCENARIUL 1 — Utilizator nou (cold start)")

    print("\n1a. Contul nu are încă artiști, mood sau istoric.")
    print("    Nu ghicim un gust: lista acoperă tot intervalul de energie,")
    print("    cu tempouri alternante, de la artiști cunoscuți.")
    recs = recommend([], profiles=profiles)
    for rank, rec in enumerate(recs, 1):
        energy = rec["match_features"][0]["track"]
        tempo = rec["match_features"][1]["track"] * 250
        print(f"  {rank:>2}. energie {energy:.2f}  tempo {tempo:>3.0f} BPM  "
              f"{rec['name'][:30]:<30} {rec['primary_artist'][:24]}")

    print("\n1b. La înregistrare alege mood-ul „Calm”.")
    seed = np.array([MOOD_PROFILES["calm"][feature] for feature in FEATURES])
    vector_line("profil de pornire", seed)
    starters = preset_artists(load_data(), "calm")
    print(f"  artiști propuși pentru „Calm”: {', '.join(starters)}")
    recs = recommend([], user_profile=seed, base_profile=seed, profiles=profiles)
    print("  Recomandări înainte să aleagă vreun artist (doar din mood):")
    show(recs, reason=False)

    print("\n1c. Alege un singur artist propus — e suficient pentru un profil.")
    recs = recommend([starters[0]], profiles=profiles)
    show(recs)
    print(f"  Exemplu de motiv: {recs[0]['reason']}")


def scenario_feedback(profiles) -> None:
    title("SCENARIUL 2 — Evoluția recomandărilor după feedback")
    picks = ["Rage Against The Machine"]
    base = profiles[picks[0]].copy()
    print(f"\nAscultătorul alege: {picks[0]}")
    vector_line("profil (RATM)", base)

    before = recommend(picks, user_profile=base, base_profile=base, profiles=profiles)
    print("\nRunda 0 — Top 10 inițial:")
    show(before)

    # Interactions with one category of items: acoustic, quiet tracks.
    cache = load_cache()
    acoustic_artist = "Elliott Smith"
    row_codes = np.asarray(cache.artist_codes)
    code = cache.artist_index(acoustic_artist)
    rows = np.flatnonzero(row_codes == code)
    X = np.asarray(cache.features)
    acoustic_rows = rows[np.argsort(-X[rows, FEATURES.index("acousticness")])][:3]
    liked = [cache.metadata_of_row(int(row)) for row in acoustic_rows]

    print(f"\nInteracțiuni: dă like la 3 piese acustice de {acoustic_artist}:")
    profile = base.copy()
    for track in liked:
        profile = update_profile(profile, track_vector(track["id"]))
        print(f"  ♥ {track['name']}")
    vector_line("profil (RATM)", base)
    vector_line("profil după like", profile)
    delta = profile - base
    biggest = np.argsort(-np.abs(delta))[:2]
    print("  cele mai mari schimbări: " + ", ".join(
        f"{SHORT[i]} {delta[i]:+.2f}" for i in biggest))

    print("\n  Regula: profil_nou = 0.7 · profil_vechi + 0.3 · piesa_apreciată.")
    print("  Fiecare piesă apreciată devine referință (sunetul ei, nu media artistului);")
    print("  profilul mutat devine și el referință.")

    disliked = before[0]
    print(f"\nDă și „Nu-mi place” la: {disliked['name']} — {disliked['primary_artist']}")
    exclude = {str(t["id"]) for t in liked} | {str(disliked["id"])}
    after = recommend(
        picks,
        user_profile=profile,
        base_profile=base,
        exclude_ids=exclude,
        known_artists=[acoustic_artist],
        liked_tracks=[(f"{t['name']} by {acoustic_artist}", track_vector(t["id"])) for t in reversed(liked)],
        profiles=profiles,
    )
    print("\nRunda 1 — Top 10 după feedback:")
    show(after)
    kept = {r["id"] for r in before} & {r["id"] for r in after}
    print(f"\n  Piese păstrate din runda 0: {len(kept)}/10. "
          f"Piesa respinsă mai apare: {disliked['id'] in {r['id'] for r in after}}.")


def scenario_multi_and_long_tail(profiles) -> None:
    title("SCENARIUL 3 — Mai mulți artiști + long tail")
    picks = ["Rage Against The Machine", "Norah Jones"]
    print(f"\nArtiști aleși: {' + '.join(picks)} (sunete opuse)")

    print("\n3a. Doar după scor (varianta inițială):")
    show(recommend(picks, profiles=profiles, fair_share=False))
    print("  → Zona RATM e mai densă, așa că ia toate locurile; Norah Jones dispare.")

    print("\n3b. Cu alocare echitabilă (fiecare artist ales primește rând pe rând un loc):")
    standard = recommend(picks, profiles=profiles)
    show(standard)

    codes, _, counts = _artist_columns()
    threshold = long_tail_threshold(codes, counts)
    cache = load_cache()

    def tail_stats(recs):
        sizes = [cache.track_count_of(r["primary_artist"]) for r in recs]
        return float(np.median(sizes)), sum(size <= threshold for size in sizes)

    print(f"\n3c. Long tail. Datasetul nu are coloană de popularitate, așa că folosim")
    print(f"    mărimea catalogului artistului. Prag: ≤ {threshold:.0f} piese")
    print(f"    (jumătate din piese aparțin artiștilor sub prag;"
          f" {np.mean(counts <= threshold):.0%} dintre artiști).")
    deep = recommend(picks, deep_cuts=True, profiles=profiles)
    print("\n  Deep Cuts activat:")
    show(deep)
    for label, recs in (("Standard", standard), ("Deep Cuts", deep)):
        median_size, in_tail = tail_stats(recs)
        print(f"  {label:<10} mediana catalogului artiștilor recomandați: {median_size:>5.0f} piese;"
              f" din long tail: {in_tail}/10")


SCENARIOS = {
    "1": scenario_cold_start,
    "2": scenario_feedback,
    "3": scenario_multi_and_long_tail,
}


def main() -> int:
    if load_cache() is None:
        print("Cache-ul lipsește: rulează întâi backend/scripts/build_cache.py")
        return 1
    profiles = artist_profiles()
    chosen = sys.argv[1:] or list(SCENARIOS)
    for key in chosen:
        if key not in SCENARIOS:
            print(f"Scenariu necunoscut: {key} (alege 1, 2 sau 3)")
            return 1
        SCENARIOS[key](profiles)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
