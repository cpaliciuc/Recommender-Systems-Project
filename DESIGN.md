# Vinyl Crate design system

## Direction

Vinyl Crate is a personalized discovery app, not a record-library simulator. New
listeners choose artists once; returning listeners land on Home. Familiar Home, Search,
and Your Collection navigation does the structural work, while restrained record-label
details preserve the app's own identity.

## Visual language

- **Canvas:** warm paper `#f5f0e8`, with pale paper surfaces for cards and controls.
- **Ink:** deep brown `#2a1f1a` for primary text and navigation.
- **Action:** record red `#c41e3a`; warm tan `#d4a574` is a secondary accent.
- **Type:** Zilla Slab for display and track titles, Archivo for controls and body copy,
  Courier Prime only for small annotations.
- **Signature:** the small spinning record label in the brand and taste-profile
  fingerprint. Do not turn content into record-shaped tiles or crate grids.
- **Media:** Deezer artwork is fetched on demand; use album art as the primary visual
  anchor and a neutral paper fallback when no match is available.

## App structure

- `/home` is the personalized recommendation feed.
- `/search` searches tracks and artists in the local catalog.
- `/collection` contains tracks the listener has liked.
- `/onboarding` collects starting artists when the account has no saved selection;
  listeners can revisit it through “Tune your taste.”
- A persistent bottom player is present outside onboarding and plays Deezer's short
  previews only. Missing previews are clearly unavailable.

## Persistence

Supabase Postgres is the source of truth for profiles, selected artists, taste vectors,
and feedback. Rehydrate the recommender's in-process state from those rows at sign-in.
Do not store recommendation, taste, feedback, or collection data in browser storage.
Supabase Auth separately manages its sign-in session.
