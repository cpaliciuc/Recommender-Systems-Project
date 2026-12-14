import { supabase } from './supabase';

const BASE = import.meta.env.VITE_API_URL || '';

/**
 * The signed-in listener's access token.
 *
 * Supabase Auth lives in the browser (it is the identity provider), but the
 * database is reached through the backend, which verifies this token and
 * derives the listener's id from it. The browser never names its own user id.
 *
 * The token is read per request rather than cached: `getSession()` is
 * synchronous against local storage, and caching it in module state races
 * with the first render, which sent an unauthenticated request and got a 401.
 */
async function currentAccessToken() {
  if (!supabase) return null;
  const { data } = await supabase.auth.getSession();
  return data?.session?.access_token ?? null;
}

async function request(path, options = {}) {
  const headers = { 'Content-Type': 'application/json', ...(options.headers || {}) };
  const token = await currentAccessToken();
  if (token) headers.Authorization = `Bearer ${token}`;

  const res = await fetch(`${BASE}${path}`, {
    ...options,
    headers,
  });

  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const body = await res.json();
      if (body.detail) detail = body.detail;
    } catch {
      /* response had no JSON body */
    }
    if (res.status === 401) {
      throw new Error(detail || 'Your session has expired. Please sign in again.');
    }
    throw new Error(detail);
  }

  return res.json();
}

export const api = {
  searchArtists: (q = '', limit = 24) =>
    request(`/api/artists/search?q=${encodeURIComponent(q)}&limit=${limit}`),

  popularArtists: (limit = 24) => request(`/api/artists/popular?limit=${limit}`),

  presets: (name) => request(`/api/presets?name=${encodeURIComponent(name)}`),

  bootstrap: (payload) =>
    request('/api/session/bootstrap', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  selectArtists: (artists) =>
    request('/api/session/select-artists', {
      method: 'POST',
      body: JSON.stringify({ artists }),
    }),

  saveSession: (artists, deepCuts) =>
    request('/api/session', {
      method: 'POST',
      body: JSON.stringify({ artists, deep_cuts: deepCuts }),
    }),

  listenerState: () => request('/api/session/state'),

  collection: () => request('/api/collection'),

  taste: () => request('/api/taste'),

  tasteArtists: () => request('/api/taste/artists'),

  saveTasteArtists: (artists, excludedArtists) =>
    request('/api/taste/artists', {
      method: 'POST',
      body: JSON.stringify({
        artists,
        excluded_artists: excludedArtists,
      }),
    }),

  saveTaste: (profile, baseProfile) =>
    request('/api/taste', {
      method: 'POST',
      body: JSON.stringify({ profile, base_profile: baseProfile }),
    }),

  recommend: (selectedArtists, deepCuts) =>
    request('/api/recommend', {
      method: 'POST',
      body: JSON.stringify({
        selected_artists: selectedArtists,
        deep_cuts: deepCuts,
      }),
    }),

  feedback: (trackId, action, trackName, artist) =>
    request('/api/feedback', {
      method: 'POST',
      body: JSON.stringify({
        track_id: trackId,
        track_name: trackName,
        artist,
        action,
      }),
    }),

  searchTracks: (q, limit = 24) =>
    request(`/api/tracks/search?q=${encodeURIComponent(q)}&limit=${limit}`),

  tracksByIds: (ids) =>
    request('/api/tracks/lookup', {
      method: 'POST',
      body: JSON.stringify({ ids }),
    }),

  trackMedia: (tracks) =>
    request('/api/media/tracks', {
      method: 'POST',
      body: JSON.stringify({ tracks }),
    }),

  artistMedia: (name) => request(`/api/media/artist?name=${encodeURIComponent(name)}`),

  artistMediaBatch: (artists) =>
    request('/api/media/artists', {
      method: 'POST',
      body: JSON.stringify({ artists }),
    }),

  profile: () => request('/api/profile'),

  /** Twenty shuffled tracks for the blind study: ten personalised, ten random. */
  evaluationRound: () => request('/api/evaluate'),

  submitEvaluation: (personalizedIds, randomIds, likedIds) =>
    request('/api/evaluate', {
      method: 'POST',
      body: JSON.stringify({
        personalized_ids: personalizedIds,
        random_ids: randomIds,
        liked_ids: likedIds,
      }),
    }),
};
