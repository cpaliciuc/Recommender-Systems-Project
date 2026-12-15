# Vinyl Crate

A music-discovery app that finds new music by the **shape of its sound**, not by who
else listened to it.

New listeners choose a few artists once. Vinyl Crate reads each artist's mean profile
across six audio features, recommends tracks that sit close to that sound, and explains
why each one appeared. Likes move the listener's taste, dislikes remove tracks, and a
blind listener study measures Precision@10 against a random baseline. Everything a
listener does persists in Supabase Postgres. Deezer artwork and 30-second previews are
looked up on demand.

**Team:** Antonio-Stefan Smarandescu and Cosmin Constantin Paliciuc

**Presentation guide (Etapa II, in Romanian):** [docs/ETAPA2.md](docs/ETAPA2.md)

---

## How the recommender works

**Type:** content-based filtering, implemented from scratch (NumPy). No collaborative
signal is used, so a listener with no history gets personal results from the first
artist they pick.

Six features, each on a 0–1 scale:

| Feature | Scale |
|---|---|
| danceability | 0–1 |
| energy | 0–1 |
| acousticness | 0–1 |
| instrumentalness | 0–1 |
| valence | 0–1 |
| tempo | `min(tempo, 250) / 250` |

**One request, in pseudocode** (`backend/app/services/recommender.py`):

```
artist_profile(a) = mean(feature_vector of every track by a)

refs = profiles of the active artists        (picked at onboarding, minus opt-outs)
     + the 10 most recently liked tracks     (each by its own sound, not its artist's mean)
     + the listener's own vector             (only once feedback has moved it)
if refs is empty: return one track per energy band        # cold start, nothing known

for every track t:
    d(t)     = min over r in refs of ||t - r||            # Euclidean, 6-D
    score(t) = 1 / (1 + d(t))

drop  tracks by picked, liked-from and opted-out artists, rated tracks,
      repeated versions of a song (Live, Remastered, Mono, Radio Edit …)
if deep cuts: keep only long-tail artists
sort by score; keep at most 2 tracks per artist
share the 10 slots fairly between refs (each ref's best, then each one's 2nd …)
if passed 3+ and liked nothing: 3 slots probe other moods  (rotating, see below)
reason(t) = nearest ref + the two features where t is closest to it
```

The **nearest** reference wins: a track only has to sound like one of your picks, not
all of them. The fair share fixes the problem this creates with dissimilar picks —
for *Rage Against The Machine + Norah Jones*, pure score ranking gave all ten slots to
the denser rock neighbourhood; now each artist gets five.

Every recommendation explains itself, for example
`Close to Norah Jones · 95% match — energy 0.14 vs 0.17, acoustic 0.72 vs 0.74`.
The two features shown are the ones where the track is close to its reference *and* the
reference is far from the catalogue average, i.e. the features that characterise it.

**Feedback**

- A like moves the taste vector toward the track: `new = 0.7 · old + 0.3 · liked`.
  Once it has moved, the vector becomes a reference of its own.
- The liked track itself becomes a reference too (the 10 most recent likes): its
  reason reads `Because you liked Going Nowhere by Elliott Smith`. An earlier version
  used the liked artist's whole-catalogue mean, which pulled the feed away from what
  the listener actually liked; one rock song from a folk singer says nothing about the
  rest of their records.
- A listener who passes on three tracks and likes none is telling the system its
  references are wrong. Three of the ten slots then go to other moods — corners of the
  energy × valence × danceability space, farthest from the references first, a new set
  every three passes.
- A dislike removes the track from every future recommendation set.
- The starting profile stays visible as a dashed shape, so you can watch taste move.
- "Tune your taste" lets the listener switch any steering artist off or on.

**Cold start**

- One artist is enough; three to five is ideal.
- A mood chosen at signup seeds the starting vector and suggests starter artists.
- **Calm** and **Surprise me** presets. Presets draw from a list of widely known artists
  across genres; which of them a mood suggests is decided by their real audio profiles
  (mood filter, then distance to the mood vector). Ranking the catalogue by size alone
  suggested five classical composers for every calm listener.
- With no artists and no mood at all, the list spans the energy range (one track per
  energy band, alternating slow and fast tempos) instead of guessing a taste.

**Long tail ("Deep cuts")**

The CSV has **no popularity column**, so familiarity is approximated by artist catalogue
size. Long tail = artists with at most 33 tracks — the median catalogue size as seen by a
track (half of all tracks sit at or below it; 91.7 % of artists do). Deep Cuts keeps only
those artists. For *RATM + Norah Jones*, the median catalogue of recommended artists
drops from 46 to 18 tracks and 10/10 picks come from the long tail (5/10 without it).

**Evaluation — blind listener study (Precision@10)**

"How am I doing?" (account menu) shows twenty tracks, shuffled: the ten the recommender
picked for the listener and ten drawn at random from the same candidate pool. The
participant marks the ones they would keep without knowing which list a track came
from. Precision@10 = kept tracks in a list ÷ 10. Each submission is stored in
`public.evaluations`; the sheet then shows the result across all participants (through
an aggregate-only database function, so no listener can read another's answers).

---

## Architecture

```
 Browser (React + Vite)                 FastAPI backend (Python)                    Supabase
 ┌──────────────────────┐  /api + JWT  ┌──────────────────────────────────┐  SQL   ┌──────────────┐
 │ Home, Search, Tune,  │─────────────▶│ verify JWT (JWKS, ES256)         │───────▶│ Postgres     │
 │ Collection, study    │              │ recommender.py  (NumPy, 6-D)     │  as    │ + RLS on     │
 │                      │              │ data.py  (1.2M rows, .npy cache) │ "auth- │ every table  │
 │ Supabase Auth ───────┼── sign-in ──▶│ db.py    (pool, health-checked)  │ enti-  └──────────────┘
 └──────────────────────┘    (token)   │ deezer.py (lru_cache, 5 threads) │ cated"        ▲
                                       └──────────────┬───────────────────┘               │
                                                      │ on demand                   Supabase Auth
                                                      ▼                             (issues JWT)
                                               Deezer public API
                                         (artwork, 30-second previews)
```

**One request, end to end** — the listener likes a track:

1. React sends `POST /api/feedback` with `Authorization: Bearer <Supabase access token>`.
   In development Vite proxies `/api` to `localhost:8000`.
2. FastAPI verifies the token's ES256 signature against the project's public JWKS
   (`services/auth.py`) and takes the listener id from the token — never from the body.
3. `services/db.py` borrows a pooled Postgres connection (checked before use, so one the
   server closed while idle is replaced, not handed out), drops to the `authenticated`
   role and installs the listener's JWT claims. `auth.uid()` then returns their id and
   the row-level-security policies in `supabase/schema.sql` decide what the query may touch.
4. The like is stored, the taste vector moves (`0.7 · old + 0.3 · track`), and the
   React feed asks for `POST /api/recommend` again and updates in place.
5. `recommender.py` scores all 1.2 million tracks with NumPy over the precomputed cache
   (~0.2 s), and the browser fetches artwork and previews for the ten results through
   `/api/media/tracks` (Deezer, cached in the backend process).

**Startup:** the FastAPI lifespan loads the catalogue once (and builds `dataset/cache/`
if it is missing), so requests never touch the CSV.

**Why the catalogue is vectorised:** the work that does not depend on the listener —
the 1.2M × 6 feature matrix, 83,539 artist profiles, tracks per artist, the
repeated-version mask — is computed once by `build_cache.py` and saved as NumPy arrays.
Per request only vector arithmetic is left: ~0.2–0.3 s instead of ~20 s on a laptop, and
`verify_cache.py` shows both paths return identical recommendations.

## The user model

What we collect, where it lives, and what it does:

| Data | Where it lives | What it does |
|---|---|---|
| Display name | `public.profiles` | Greeting only |
| Age **band** (never a birth date) | `public.profiles` | Signup detail; does not affect recommendations |
| Mood preferences | `public.profiles` | Seed the starting vector and the starter artists |
| Picked artists, opt-outs, Deep Cuts flag | `public.sessions` | Reference points for scoring |
| Taste vector + starting vector | `public.taste_profiles` | Six numbers each, updated on every like |
| Likes / dislikes | `public.feedback` | Move the vector, add references, remove tracks |
| Study answers | `public.evaluations` | Precision@10, personal vs random |

Row-level security is on for every table: a listener can read and write only their own
rows. The browser never talks to the database; the backend verifies the Supabase access
token (public JWKS, ES256), then queries as the `authenticated` role with the listener's
claims, so the RLS policies apply to every backend query too.

---

## Data

**Source:** [Spotify 1.2M+ Songs](https://www.kaggle.com/datasets/rodolfofigueroa/spotify-12m-songs)
by Rodolfo Figueroa, from Kaggle (`tracks_features.csv`, 1,204,025 rows, 24 columns).

The pipeline (`backend/app/services/data.py`, `backend/scripts/build_cache.py`):

- drops rows with missing key values (3) and duplicate track ids (0);
- treats **tempo 0 BPM** (2,777 tracks where no beat was detected) as missing and gives
  those tracks the median detected tempo, instead of pinning them — and their artists'
  profiles — to the slow end of the axis;
- normalises tempo to `min(tempo, 250) / 250`;
- takes the first name in `artists` as the primary artist (277,736 tracks list more
  than one);
- hides **113,538 repeated versions** of a song by the same artist (`Song - Live`,
  `Song (Remastered 2009)`, `Song - Mono Version` …), keeping the plain title.

`python backend/scripts/dataset_report.py` prints these numbers, real example rows, and
the other special cases (compilation credits such as *Various Artists*, year 0, the most
prolific artists — classical composers dominate).

The CSV is 330 MB, past GitHub's 100 MB file limit, so it is **not committed**; the
fetch script downloads it. The precomputed NumPy cache (`dataset/cache/`, ~100 MB,
git-ignored) makes a recommendation take ~0.2 s instead of ~20 s;
`backend/scripts/verify_cache.py` proves both paths give identical results.

Artist photos, album covers, and previews come from the **Deezer public API**, requested
only for what is on screen and cached in the backend process.

---

## Running it

Requirements: Python **3.10+**, Node 18+, a Supabase project. Commands run from the
repository root; Windows PowerShell variants are shown second.

### 1. Python environment and dataset

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.txt
.venv/bin/python backend/scripts/fetch_dataset.py     # CSV + cache, no Kaggle account needed
```

```powershell
py -m venv .venv
.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
.venv\Scripts\python.exe backend\scripts\fetch_dataset.py
```

If the download is blocked, unzip `tracks_features.csv` from the
[Kaggle page](https://www.kaggle.com/datasets/rodolfofigueroa/spotify-12m-songs) into
`dataset/` and run `backend/scripts/build_cache.py`. Rebuild the cache whenever the CSV
or the cleaning rules change.

### 2. Supabase

1. Create a project at [supabase.com](https://supabase.com).
2. Copy `backend/.env.example` to `backend/.env` and set `DATABASE_URL` (or the discrete
   `host`/`port`/`database`/`user`/`password`) and `SUPABASE_URL`.
3. Apply the schema and every migration (idempotent, safe to re-run):
   `.venv/bin/python backend/scripts/apply_schema.py` — or paste `supabase/schema.sql`
   and then each file in `supabase/migrations/` (in date order) into the SQL editor.

### 3. Backend

```bash
.venv/bin/python -m uvicorn backend.app.main:app --reload --reload-dir backend
```

The API listens on `http://localhost:8000` (`/docs` for the OpenAPI UI) and answers
`GET /api/health` once the catalogue is loaded.

### 4. Frontend

```bash
cd frontend
npm install
cp .env.example .env        # set VITE_SUPABASE_URL and VITE_SUPABASE_PUBLISHABLE_KEY
npm run dev -- --host 127.0.0.1
```

Open `http://127.0.0.1:5173`. Vite proxies `/api` to the backend. Routes: `/onboarding`,
`/home`, `/search`, `/collection`, `/tune`.

No secret goes to the browser: `frontend/.env` holds only the project URL and the
publishable key. Both `.env` files are git-ignored.

### 5. Checks

```bash
.venv/bin/python -m unittest discover -s backend/tests -v    # 40 offline tests
.venv/bin/python -m compileall -q backend
npm --prefix frontend run build
.venv/bin/python backend/scripts/e2e_check.py                # live API, needs the test account
```

`e2e_check.py` signs in with `TESTING_USER_EMAIL` / `TESTING_USER_PASSWORD` from
`frontend/.env` and exercises the whole API, including the study (it withdraws its own
answers afterwards). `backend/scripts/clear_listener.py <user-id>` wipes a test
listener's rows.

### 6. Demo scenarios

```bash
.venv/bin/python backend/scripts/demo_scenarios.py      # all three, or pass 1 / 2 / 3
.venv/bin/python backend/scripts/dataset_report.py
.venv/bin/python backend/scripts/reset_demo_account.py  # test account back to a new listener
```

1. **New listener (cold start):** no artists → energy spread; mood "Calm" → seeded
   vector and starter artists; a single artist → full personal list.
2. **Taste evolution:** a Rage Against The Machine listener likes three acoustic
   Elliott Smith tracks and passes on one pick; the vector moves (acousticness +0.59,
   energy −0.32) and the next Top 10 mixes RATM, the three liked tracks, and the moved
   profile (2 slots each); only 2 of the first ten survive.
3. **Several artists + long tail:** RATM + Norah Jones with and without the fair share,
   then Deep Cuts.

---

## Project layout

```
backend/
  app/
    api/routes/   artists, sessions, tracks, media, recommendations, profiles
    services/     data (cleaning, cache), recommender, presets, Deezer media,
                  auth (JWKS), db (RLS-scoped Postgres), listeners
    schemas.py    request and response models
    main.py       FastAPI app and startup lifecycle
  scripts/
    fetch_dataset.py    download the catalogue and build the cache
    build_cache.py      build the vectorised cache
    verify_cache.py     prove the cached path matches the pandas path
    dataset_report.py   dataset numbers and special cases
    demo_scenarios.py   the three prepared demo flows
    reset_demo_account.py  reset the test account before a demo
    apply_schema.py     apply the schema and migrations to Supabase
    clear_listener.py   wipe a test listener's rows
    e2e_check.py        end-to-end API check
  tests/          offline unit tests (no dataset, no network)
frontend/
  src/
    api.js              backend client, sends the bearer token per request
    supabase.js         auth client
    components/         AuthScreen, ArtistSelect (onboarding), Home, TrackCard,
                        SearchPage, CollectionPage, TuneTaste, EvalSheet (study),
                        TasteFingerprint, PreviewPlayer, ProfileMenu
supabase/
  schema.sql      tables, row-level security, grants
  migrations/     later changes, applied in date order
docs/
  ETAPA2.md       presentation guide (Romanian)
dataset/          tracks_features.csv and cache/ — fetched / generated, not committed
```

---

## API

| Method | Route | Purpose |
|---|---|---|
| `GET` | `/api/health` | Readiness check |
| `GET` | `/api/artists/search?q=` | Artist search |
| `GET` | `/api/artists/popular?limit=` | Most-prolific artists |
| `GET` | `/api/presets?name=calm\|surprise\|<mood>` | Starter artists |
| `GET` | `/api/features` | Recommender feature names |
| `POST` | `/api/session/bootstrap` | Store signup details, return starter artists |
| `POST` | `/api/session/select-artists` | Set the picked artists, reset the profile |
| `POST` | `/api/session` | Save selected artists and Deep Cuts preference |
| `GET` | `/api/session/state` | Everything persisted about the listener |
| `GET` / `POST` | `/api/taste` | Current and starting taste vectors |
| `GET` / `POST` | `/api/taste/artists` | The artists steering the mix, and the opt-outs |
| `POST` | `/api/recommend` | Score and rank the catalogue, with reasons |
| `POST` | `/api/feedback` | Like / unlike / dislike; likes move the taste vector |
| `GET` | `/api/collection` | The tracks the listener has saved |
| `GET` | `/api/tracks/search?q=` | Search catalogue tracks |
| `POST` | `/api/tracks/lookup` | Load saved tracks from the catalogue |
| `GET` / `POST` | `/api/media/artist(s)`, `/api/media/tracks` | Deezer artwork and previews |
| `GET` | `/api/profile` | Current profile, counts and picks |
| `GET` | `/api/evaluate` | A blind study round: 10 personal + 10 random, shuffled |
| `POST` | `/api/evaluate` | Score one participant's answers, store them |
| `GET` | `/api/evaluate/summary` | Study result across all participants |

Listener routes need `Authorization: Bearer <token>`; the listener is identified by the
token only, never by an id in the request body.

---

## Sources and attribution

- Dataset © Rodolfo Figueroa, *Spotify 1.2M+ Songs*, Kaggle (non-commercial use).
- Content-based filtering: Google for Developers, *Recommendation Systems — Content-based
  filtering*, developers.google.com/machine-learning/recommendation/content-based/basics.
- Related task: ACM RecSys Challenge 2018 (automatic playlist continuation).
- Artist photography and album artwork are served by Deezer and remain the property of
  their owners; the app stores links, never copies.
