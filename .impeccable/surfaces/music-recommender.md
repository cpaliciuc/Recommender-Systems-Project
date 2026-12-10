# Surface Brief: Music Recommender — Vinyl Crate

## Direction Contract

**THESIS:** Vinyl Crate is a personalized music-discovery app, not a record-library simulator. Artist selection is first-run onboarding; returning listeners land on a recommendation Home.

**OWN-WORLD:** Keep the warm paper (#f5f0e8), ink (#2a1f1a), record red (#c41e3a), and tan (#d4a574). Use the existing clear sans-serif UI and restrained record-label mark in the brand/player; avoid crate grids and record-shaped content cards.

**STORY:** A new listener picks artists once. Their choices and feedback persist in Supabase; future visits open a personalized feed. Each recommendation explains its match and can play a short preview when Deezer provides one.

**FIRST VIEWPORT:** Familiar Home, Search, and Your Collection navigation. Home leads with album-art recommendations, match reasons, and like/pass actions. A compact bottom player handles 30-second previews. First-time setup follows sign-in; returning listeners go straight to Home.

**FORM:** User-selected Record Signals, candidate 4 of the grounded list. seed:63d0e202c6ac69ec.

**FINISH:** unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance.

---

## Scope

- **Mode:** Operate
- **Platform:** Web
- **Build path:** Code-led
- **Stack:** React frontend, FastAPI backend, Supabase (auth + DB)

## Audience

Music discoverer with no listening history. Creates account, picks artists, gets recommendations, likes/dislikes tracks, sees taste evolve.

## Key Interactions

1. **First-run onboarding:** Search and choose artists once, then save them to the authenticated Supabase session.
2. **Personalized Home:** Returning listeners see recommendations, explanations, artwork, and feedback actions without repeating onboarding.
3. **Track preview:** Play available Deezer previews in the persistent bottom player; missing previews remain unavailable rather than implying full streaming.
4. **Search and collection:** Search artists/tracks and revisit liked tracks through conventional app navigation.
5. **Taste and evaluation:** Likes/dislikes update the profile; retain the six-feature fingerprint and Precision@10 evaluation as secondary views.

## States

- New account: artist onboarding with search and starter presets.
- Returning account: load saved taste and open personalized Home.
- Loading: skeletons for artist search and recommendation cards; artwork loads lazily.
- Preview: ready, playing, paused, ended, and unavailable.
- Feedback: likes update the taste profile; dislikes leave the current recommendations.
- Edge: no saved artists or no recommendations → clear setup/retry actions.

## Constraints

- UI language: English
- Storage: Supabase PostgreSQL profiles, sessions, taste_profiles, and feedback; no application data in localStorage
- Feedback: EMA α = 0.3
- Long-tail: popularity < 30
- Media: resolve Deezer artwork and short previews on demand for visible/search results and recommendations; cache lookups instead of enriching the full CSV
- No secrets in repo
- Deploy: Vercel (frontend) + Render/Railway (backend) + Supabase

## Open Decisions (Resolved)

- ~~Visual identity~~ → Vinyl Crate
- ~~Storage~~ → Supabase
- ~~Feedback formula~~ → EMA α = 0.3
- ~~Long-tail~~ → popularity < 30
- ~~UI language~~ → English
