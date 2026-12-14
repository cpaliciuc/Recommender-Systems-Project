# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Stack

React frontend with React Router, FastAPI backend, pandas/NumPy recommendation scoring, and Supabase Auth/PostgreSQL for accounts and persistent listener data.

## Users

Listeners who know a few artists and want to discover new music that sounds similar. New listeners do not need listening history; they establish a starting taste by choosing artists once.

## Product Purpose

Vinyl Crate helps listeners discover tracks that match their musical taste. It recommends music from selected artists and listener feedback, explains why tracks appear, and lets listeners search, save favorites, and play available short previews.

Success means a returning listener can continue discovering music from a personalized Home feed without repeating artist setup, while their taste and collection persist across visits.

## Positioning

Recommendations are based on artist-profile centroids in a six-dimensional audio-feature space and nearest-artist Euclidean distance, rather than collaborative filtering. This supports discovery for listeners with no prior listening history.

## Operating Context

- First visit: create an account, choose a few artists, and establish an initial taste profile.
- Later visits: restore the listener's saved taste and open Home.
- Home, Search, and Collection are separate navigable routes.
- Listeners can inspect recommendation reasons, give like/dislike feedback, search the catalog, revisit liked tracks, and play available 30-second previews.

## Capabilities and Constraints

**Catalog:** Uses the Kaggle "Spotify 1.2M+ Songs" dataset by Rodolfo Figueroa (`dataset/tracks_features.csv`). The source must be cited. The pipeline removes missing values and duplicate track IDs, treats a tempo of 0 BPM as missing (median tempo), and hides repeated versions of a song by the same artist (Live, Remastered, Mono, Radio Edit …).

**Audio features:** danceability, energy, acousticness, instrumentalness, valence, and `min(tempo, 250) / 250`, scaled to 0–1.

**Recommendation scoring:**
- Artist profile = mean feature vector of that artist's tracks.
- Track distance = Euclidean distance to the nearest selected artist profile.
- Score = `1 / (1 + distance)`.
- Selected artists and repeated track versions are excluded; at most two tracks per artist appear in the top ten.
- The ten slots are shared fairly between the reference points (each one's best track, then each one's second best …), so one artist with a dense neighbourhood cannot take the whole list.
- Each recommendation names its nearest reference and the two features that explain the match.

**Feedback:** Likes currently move the profile using `new = 0.7 · old + 0.3 · liked`; dislikes exclude tracks from future recommendations. Each of the 10 most recent liked tracks also steers the mix by its own sound (not its artist's catalogue mean). After three passes with no like, three slots explore other moods (rotating corners of energy × valence × danceability). The intended feedback-update formula remains an open product decision.

**Long-tail discovery:** The dataset has no popularity column. Deep Cuts keeps only tracks by artists with small catalogues (artist track count at or below the median catalogue size seen by a track, 33). The long-tail strategy and threshold remain open product decisions.

**Cold start:** A mood at signup seeds the starting vector. Presets (Calm, Surprise me, moods) draw from a list of widely known artists, chosen among by their audio profiles. With no artists and no mood, the list spans the energy range.

**Evaluation:** "How am I doing?" runs a blind listener study: ten personalised and ten random tracks, shuffled; Precision@10 per list is stored per submission and shown aggregated across participants.

**Persistence:** Profiles, selected artists, taste vectors, feedback, and liked collection are stored in Supabase PostgreSQL. Application data is not stored in browser localStorage. Supabase Auth manages the authentication session separately.

**Tuning the mix ("Tune your taste"):** A dedicated screen, reachable from the account menu, lists the artists that steer the recommendations: the ones picked at onboarding and the ones discovered by liking a track. Any artist can be switched off — it then stops shaping the mix and its tracks are no longer suggested — and artists can be added or removed outright. Opt-outs are persisted alongside the original picks, so a listener who switches an artist back on gets their original choice back. Removing every artist does not strand the listener: the taste profile keeps whatever it had, and the screen offers a way back.

**Media:** Artist and album artwork and short previews are requested from the Deezer public API on demand and cached by the backend. The app does not require enriching the full catalog CSV.

**Open decisions:**
- The desired feedback-update formula.
- The long-tail discovery strategy and threshold.
- Whether the interface should support English, Romanian, or both.

## Brand Commitments

- Product name: Vinyl Crate.
- Preserve the warm vinyl identity while using familiar music-discovery navigation and interaction patterns.
- Cite the Kaggle dataset source.
- Do not commit secrets.

## Evidence on Hand

- Dataset: `dataset/tracks_features.csv`, sourced from Kaggle.
- Implemented web app with onboarding, Home, Search, Collection, recommendation feedback, and short-preview playback.
- Implemented content-based scoring using six audio features and artist profiles.
- No testimonials, user counts, or recommendation-quality benchmarks are established; do not invent them.

## Product Principles

1. Make recommendation matches explainable.
2. Treat cold-start onboarding as a one-time starting point; returning listeners continue from Home.
3. Keep listener taste, feedback, and collection persistent in Supabase.
4. Request artwork and previews on demand instead of requiring full-catalog enrichment.
5. Keep feedback and the resulting taste profile visible to the listener.
6. Let the listener reshape the mix at any time, not only at first-run onboarding.

## Accessibility & Inclusion

No product-specific requirement established beyond standard web accessibility (WCAG AA). Interface language support remains undecided.
