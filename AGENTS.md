# Vinyl Crate — agent guide

Content-based music recommender. React + Vite frontend, FastAPI backend, Supabase
(Postgres + Auth) for persistence, Deezer public API for artwork/previews.
Product truth lives in `PRODUCT.md`; keep it in sync when product decisions change.

## Design work goes through Impeccable

**Any change to the frontend's look, layout, copy, or interaction design must use
the `impeccable` skill** — load it with the skill tool before editing UI code, then
follow its setup (run `impeccable context`, read the surface brief and
`reference/craft-floor.md`). Do not restyle the app ad hoc.

The durable context is already in the repo: `PRODUCT.md`, `.impeccable/config.json`,
and `.impeccable/surfaces/music-recommender.md` (mode: Operate, web, code-led;
own-world: warm paper `#f5f0e8`, ink `#2a1f1a`, record red `#c41e3a`, tan
`#d4a574`). After finishing a UI change, run the mechanical detector:
`.opencode/skills/impeccable/scripts/impeccable detect --json --changed`
(pass the changed files instead of `--changed` when there is no git).

## Run and verify

Commands below are Windows PowerShell, from the repo root; on macOS/Linux use
`.venv/bin/python` (Python 3.10+) instead of `.venv\Scripts\python.exe`. There is no `opencode.json`,
no CI config, no lint/typecheck config, and no JS test runner — the checks below
are the whole verification story.

```powershell
# Backend (uses the existing .venv at the repo root; do not recreate per task)
.venv\Scripts\python.exe -m uvicorn backend.app.main:app --reload   # :8000, /docs

# Frontend
npm --prefix frontend run dev -- --host 127.0.0.1                   # :5173

# Verification (all three; the project has no other gates)
npm --prefix frontend run build
.venv\Scripts\python.exe -m unittest discover -s backend\tests -v
.venv\Scripts\python.exe -m compileall -q backend
```

- Tests run from the repo root and import via the `backend.` package prefix
  (`from backend.app...`). They do not load the CSV or hit the network; no server
  or Supabase needed. A single test:
  `.venv\Scripts\python.exe -m unittest backend.tests.test_persistent_session -v`
- PowerShell prints `NativeCommandError` and exit code 1 whenever a native command
  writes to stderr (uvicorn's INFO lines, unittest's per-test output). That is not
  a failure — read the output (`OK`, `✓ built`) instead of the exit code.
- If port 8000 is already bound, the user usually has the backend running in their
  own terminal; another instance is not needed. `--reload` picks up `.py` edits.
- Dataset load happens once at startup in the FastAPI lifespan (~10–20 s for the
  345 MB CSV). Endpoints that need the catalog are not fast on first request.

## Architecture — the parts that are easy to get wrong

- **Backend entry:** `backend/app/main.py` builds the app; `backend/main.py` is only
  a compatibility shim. Routes are aggregated in `backend/app/api/router.py`
  (health, artists, tracks, media, sessions, recommendations, profiles). Scoring
  lives in `services/recommender.py`, catalog in `services/data.py`, cold-start
  presets in `services/presets.py`.
- **The backend owns the database.** The browser talks only to the FastAPI API;
  the backend talks to Postgres. Supabase Auth still runs in the browser (it is
  the identity provider), but the access token is sent to the API as a bearer
  token, and the backend derives the listener's id from the token — never from a
  request body.
  - `services/auth.py` verifies the token against the project's **public JWKS**
    (`<supabase-url>/auth/v1/.well-known/jwks.json`). This project signs with
    asymmetric ES256, so **no signing secret is needed on the server**.
  - `services/db.py` connects with the `postgres` role but drops to
    `authenticated` per transaction and sets the listener's JWT claims, so
    `auth.uid()` returns their id and the **RLS policies in `supabase/schema.sql`
    still apply**. Never use `service_connection()` for listener data — it
    bypasses RLS.
  - `services/listeners.py` reads/writes the listener's rows; `services/config.py`
    reads `backend/.env` (secrets — never expose them to the browser).
  - **A new persisted field needs one change**, not three: add the column in
    `supabase/schema.sql`, then read/write it in `services/db.py` +
    `services/listeners.py`. There is no in-memory mirror and no
    `/api/session/restore` any more — the database is the single source of
    truth, so a reload is just a read and a backend restart loses nothing.
- **Do not put app data in localStorage.** Supabase Auth manages the auth
  session separately; the API client (`frontend/src/api.js`) reads the access
  token per request and attaches it as `Authorization: Bearer <token>`.
- **Media is fetched on demand, not pre-enriched.** `services/deezer.py` does
  `lru_cache`d httpx lookups (5 s timeout); `routes/media.py` fans out track lookups
  through a ThreadPoolExecutor. The frontend merges results into track state by id
  (`App.jsx` `loadTrackMedia`). Artwork/previews therefore need network at runtime
  and return empty strings on failure — always render a fallback, never assume
  `album_cover_url` or `preview_url` exists. There is no batch enrichment path
  any more: `services/data.py` reads only the original `dataset/tracks_features.csv`.
- **The Deezer lookup ladder is measured, not guessed.** Free text
  (`artist name`) is the primary query and finds ~48 of 60 sampled tracks; the
  advanced syntax (`artist:"X" track:"Y"`) almost never matches and is only a
  fallback; a title-only match is used when Deezer has never heard of the artist
  (the dataset credits cover versions to the performer). Candidates are scored on
  artist (0.6) + title (0.4) and rejected below 0.9, and name comparison is
  **token-aware**: "Various Artists" must not match "Artist".
- **Frontend routing:** React Router v6 (`/`, `/search`, `/collection`, `/tune`,
  plus onboarding redirect) in `App.jsx`; Vite proxies `/api` to `localhost:8000` in
  dev. Set `VITE_API_URL` only when the API is not on that proxy.

## Dataset gotchas (verified against the CSV, not the docs)

- There is **no `popularity` column** in this CSV. Deep Cuts keeps only the long tail
  by artist catalogue size (artist track count at or below the median seen by a
  track, 33), and track search orders by artist track count. Don't introduce
  popularity-based filtering or sorting.
- 2,777 rows have tempo 0 (no beat detected); `_clean` replaces it with the median
  detected tempo. Repeated versions of a song ("- Live", "(Remastered)" …) are hidden
  by `version_duplicate_mask` in `services/data.py`; rebuild the cache after changing
  either rule.
- `primary_artist` is parsed from a Python-list-literal string in `artists`;
  compilation credits like "Various Artists" dominate track counts and are excluded
  from presets via `NON_ARTIST_CREDITS` in `services/presets.py`. Preset pools are
  ranked by track count, which skews heavily toward classical catalogues.
- `services/presets.py` caches the artist table on `df.attrs["_artist_cache"]`;
  `services/data.py` caches the cleaned frame in a module global and the artist
  profile vectors on `df.attrs["_artist_profiles_cache"]` (grouping 1.2M rows
  takes ~45 s, so it must stay cached). Restart the backend if you swap the
  dataset file.
- **The dataset has a vectorized disk cache.** `backend/scripts/build_cache.py`
  precomputes the request-independent work (feature matrix, artist codes and
  profiles, track counts, repeated-version mask) into `dataset/cache/*.npy`.
  The FastAPI lifespan builds it automatically when it is missing, so a fresh
  clone works. It makes a recommendation ~0.7 s instead of ~59 s — an 89x
  speedup, verified to give identical results
  (`backend/scripts/verify_cache.py` compares both paths).
  Rebuild it after changing the CSV:
  `.venv\Scripts\python.exe backend\scripts\build_cache.py`.
  `dataset/cache/` is git-ignored (~102 MB of generated arrays).

## Conventions worth keeping

- `PRODUCT.md` currently lists as **open** product decisions: the feedback-update
  formula, the long-tail strategy/threshold, and UI language (EN/RO/both). Do not
  present these as settled; the root `README.md` still has older demo/deployment
  wording and is not authoritative where it conflicts with `PRODUCT.md`.
- Dataset citation (Kaggle "Spotify 1.2M+ Songs" by Rodolfo Figueroa) must stay in
  user-facing docs. Never commit secrets. Two git-ignored env files hold config:
  - `frontend/.env` — `VITE_SUPABASE_URL`, `VITE_SUPABASE_PUBLISHABLE_KEY` (new
    Supabase key naming — not `VITE_SUPABASE_ANON_KEY`), `VITE_API_URL`, plus
    `TESTING_USER_EMAIL` / `TESTING_USER_PASSWORD` for the check scripts.
  - `backend/.env` — the Postgres connection (`host`/`port`/`database`/`user`/
    `password` or a `DATABASE_URL`) and `SUPABASE_URL`. **Never** copy the
    database password or any secret into `frontend/.env`.
- The Supabase schema is `supabase/schema.sql` plus every file in
  `supabase/migrations/` (feedback RPC, excluded artists, the `evaluations` study
  table with its aggregate-only `evaluation_summary()` function). Apply it with
  `.venv\Scripts\python.exe backend\scripts\apply_schema.py` (uses
  `backend/.env`; idempotent) or by pasting it into the Supabase SQL editor.
  The schema needs **explicit table grants** for `authenticated` — this
  project's default privileges only grant that role TRUNCATE/REFERENCES/TRIGGER,
  so without the `grant` statements every read and write fails with
  "permission denied for table" even though the RLS policies are correct.
- Authenticated flows have not been verified in the shared browser yet (it is
  unauthenticated). Treat "works in the UI" as unproven for anything past sign-in.
- Design artifacts (`PRODUCT.md`, `.impeccable/`) belong to the Impeccable skill;
  visual direction is Vinyl Crate's warm record-store identity. Don't restyle the
  app ad hoc.
