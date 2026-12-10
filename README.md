# Vinyl Crate

A music-discovery app that finds new music by the **shape of its sound**, not by who
else listened to it.

New listeners choose a few artists once. Vinyl Crate reads each artist's mean profile
across six audio features, recommends tracks that sit close to that sound, and explains
why they appeared. Returning listeners go straight to Home; searches, saved tracks,
taste, and feedback persist in Supabase Postgres. Deezer artwork and 30-second previews
are looked up on demand rather than added to the full catalog.

**Team:** Antonio-Stefan Smarandescu and Cosmin Constantin Paliciuc

---

## How the recommender works

Six features, each scaled to 0–1:

| Feature | Scale |
|---|---|
| danceability | 0–1 |
| energy | 0–1 |
| acousticness | 0–1 |
| instrumentalness | 0–1 |
| valence | 0–1 |
| tempo | `min(tempo, 250) / 250` |

**The scoring rule**

```
artist_profile = mean(feature_vector of every track by that artist)

d     = euclidean_distance(track_vector, nearest selected artist_profile)
score = 1 / (1 + d)
```

The **nearest** selected artist wins — a track only has to sound like one of your
picks, not all of them.

**Constraints**

- Artists you picked are excluded from the results.
- Repeated versions of the same track (same name, same artist) are collapsed.
- At most **2 tracks per artist** appear in the top ten.
- **Deep cuts** mode boosts the long tail: tracks by artists with small catalogues
  (artist track count at or below the dataset median). The dataset's `popularity`
  column is zero for every row and is not used. This describes the current
  implementation; the long-tail strategy and threshold remain open product decisions.

**Feedback**

- A like moves your profile toward that track: `new = 0.7 · old + 0.3 · liked`.
- This is the current implementation; the feedback-update formula remains an open
  product decision.
- A dislike removes the track from every future recommendation set.
- Your starting profile (the mean of your picks) stays visible as a dashed shape, so
  you can watch your taste move.
- Artists, the taste vector, likes, and dislikes are stored in the user's Supabase rows,
  then rehydrated into the recommender when they sign in.

**Cold start**

- One artist is enough; three to five is ideal.
- **Calm** preset suggests lower-energy artists.
- **Surprise me** spreads picks across the whole energy range.
- A mood selected at signup can seed an initial taste profile and suggests starter
  artists.

**Evaluation**

`GET /api/evaluate` reports Precision@10 for your personalized top ten against a
random top ten. It identifies the listener from the bearer token.

---

## The user model

What we collect, where it lives, and what it does:

| Data | Where it lives | What it does |
|---|---|---|
| Display name | `public.profiles` | Greeting only |
| Age **band** | `public.profiles` | Signup profile detail; currently does not affect recommendations |
| Mood preferences | `public.profiles` | Seeds the starting profile vector |
| Picked artists | `public.sessions` | The reference points for scoring |
| Taste vector | `public.taste_profiles` | Six numbers, updated on every like |
| Likes / dislikes | `public.feedback` | Moves the vector, removes tracks |

Row-level security is on for every table: a listener can read and write only their
own rows. The artist catalogue is public reference data.

---

## Data

**Source:** [Spotify 1.2M+ Songs](https://www.kaggle.com/datasets/rodolfofigueroa/spotify-12m-songs) by Rodolfo Figueroa, from Kaggle.

`dataset/tracks_features.csv` is read locally. The pipeline drops missing values and
duplicate track IDs, and normalises tempo to `min(tempo, 250) / 250`.

The CSV is 330 MB, which is past GitHub's 100 MB per-file limit, so it is **not
committed**. Fetch it with the script below, which downloads the Kaggle archive and
builds the vectorised cache in one go.

Artist photos, album covers, and track previews come from the **Deezer public API**.
The app requests them on demand, only for the artists and tracks it actually shows,
and caches the results in the backend process. Nothing is pre-enriched.

---

## Running it

### 1. Dataset

From the repository root, create the Python environment and install backend
dependencies:

```powershell
py -m venv .venv
.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
```

The catalogue is fetched, not committed:

```powershell
# Downloads tracks_features.csv from Kaggle and builds dataset/cache/
.venv\Scripts\python.exe backend\scripts\fetch_dataset.py
```

It needs no Kaggle account for this dataset. If the download is blocked, grab the
archive by hand from the
[Kaggle page](https://www.kaggle.com/datasets/rodolfofigueroa/spotify-12m-songs)
and unzip `tracks_features.csv` into `dataset/`, then run:

```powershell
.venv\Scripts\python.exe backend\scripts\build_cache.py
```

The cache is what makes a recommendation take about a second instead of a minute.
The backend builds it automatically at startup if it is missing.

### 2. Backend

From the repository root:

```powershell
Copy-Item backend\.env.example backend\.env
# Set DATABASE_URL and SUPABASE_URL in backend\.env.
.venv\Scripts\python.exe -m uvicorn backend.app.main:app --reload
```

The API listens on `http://localhost:8000`. It loads the dataset once at startup
(about 10–20 seconds) and serves `GET /api/health` when it is ready.
Listener features require a configured Postgres connection and Supabase URL.

### 3. Frontend

```powershell
Set-Location frontend
npm install
Copy-Item .env.example .env
# Set VITE_SUPABASE_URL and VITE_SUPABASE_PUBLISHABLE_KEY in .env.
npm run dev -- --host 127.0.0.1
```

Open `http://localhost:5173`.

The app routes are `/`, `/home`, `/search`, `/collection` and `/tune`. The root route
redirects to `/onboarding` when the signed-in account has no saved artists, otherwise
to `/home`. `/tune` is the "Tune your taste" screen: the artists that steer the mix,
the ones found through liked tracks, and a switch to opt out of any of them.

### 4. Supabase

1. Create a project at [supabase.com](https://supabase.com).
2. In the SQL editor, run `supabase/schema.sql`.
3. Run `supabase/migrations/20261208_set_listener_feedback.sql` in the SQL editor.
4. Run `supabase/migrations/20261209_add_excluded_artists.sql` in the SQL editor.
5. Copy the project URL and publishable key into `frontend/.env`.
6. User data is stored in Postgres tables; browser storage is used only by Supabase Auth
   to keep the sign-in session, not for recommendations, feedback, or collection.

`backend/scripts/apply_schema.py` applies the schema and every migration in order and
is safe to run repeatedly.

---

## Project layout

```
backend/
  app/
    api/routes/   artists, sessions, tracks, media, recommendations, profiles
    services/     data, recommender, Deezer media, auth and persistence
    schemas.py    request and response models
    main.py       FastAPI app and startup lifecycle
  main.py         compatibility entry point
frontend/
  src/
    api.js              backend client, sends the bearer token per request
    supabase.js         auth client
    components/
      AuthScreen.jsx     sign-up with name, age band and mood
      ArtistSelect.jsx   first-run artist onboarding
      Home.jsx           personalized discovery feed
      SearchPage.jsx     catalog search
      CollectionPage.jsx liked tracks
      TuneTaste.jsx      the artists steering the mix, with opt-outs
      ProfileMenu.jsx    the account menu behind the avatar
      PreviewPlayer.jsx  persistent short-preview player
      TasteFingerprint.jsx  the profile, drawn as a record label
      VinylLoader.jsx    the record that spins while a page waits
      EvalSheet.jsx      Precision@10 vs random
supabase/
  schema.sql      tables, row-level security, grants
  migrations/     later changes, applied in date order
dataset/
  tracks_features.csv  fetched, not committed (see the Data section)
  cache/               vectorised arrays, generated
backend/
  scripts/
    fetch_dataset.py    download the catalogue and build the cache
    build_cache.py      build the vectorised cache
    verify_cache.py     prove the cached path matches the pandas path
    apply_schema.py     apply the schema and migrations to Supabase
    clear_listener.py   wipe a test listener's rows
    e2e_check.py        end-to-end API smoke test
```

---

## API

| Method | Route | Purpose |
|---|---|---|
| `GET` | `/api/health` | Readiness check |
| `GET` | `/health` | Readiness check |
| `GET` | `/api/artists/search?q=` | Artist search |
| `GET` | `/api/artists/popular?limit=` | Most-prolific artists |
| `GET` | `/api/presets?name=calm\|surprise\|<mood>` | Starter artists |
| `GET` | `/api/features` | Recommender feature names |
| `POST` | `/api/session/bootstrap` | Store signup details, return starter artists |
| `POST` | `/api/session/select-artists` | Set the picked artists, reset the profile |
| `POST` | `/api/session` | Save selected artists and Deep Cuts preference |
| `GET` | `/api/session/state` | Everything persisted about the listener |
| `GET` | `/api/taste` | Current and starting taste vectors |
| `POST` | `/api/taste` | Store taste vectors |
| `GET` | `/api/taste/artists` | The artists steering the mix, and the ones opted out |
| `POST` | `/api/taste/artists` | Re-tune the artists and the opt-outs |
| `POST` | `/api/recommend` | Score and rank the catalogue |
| `POST` | `/api/feedback` | Record feedback; likes update the taste profile |
| `GET` | `/api/collection` | The tracks the listener has saved |
| `GET` | `/api/tracks/search?q=` | Search catalog tracks |
| `POST` | `/api/tracks/lookup` | Load saved tracks from the catalog |
| `GET` | `/api/media/artist?name=` | Resolve artist artwork from Deezer |
| `POST` | `/api/media/artists` | Resolve several artist portraits in one call |
| `POST` | `/api/media/tracks` | Resolve album artwork and previews from Deezer |
| `GET` | `/api/profile` | Current profile, counts and picks |
| `GET` | `/api/evaluate` | Precision@10, personalized vs random |

Listener-specific routes need an `Authorization: Bearer <token>` header. Health,
artist search and presets, catalog search and lookup, feature names, and Deezer media
routes are public. The listener is identified by the bearer token only — never by an
id in the request body.

---

## Licence and attribution

Dataset © Rodolfo Figueroa, distributed via Kaggle for non-commercial use. Artist
photography and album artwork are served by Deezer and remain the property of their
respective owners; we store links, never copies.
