import { useEffect, useState } from 'react';
import { api } from '../api';
import { IconSearch } from './Icons';
import TrackCard from './TrackCard';
import VinylLoader from './VinylLoader';

export default function SearchPage({ onPlay, onLike, likedIds }) {
  const [query, setQuery] = useState('');
  const [tracks, setTracks] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    const value = query.trim();
    if (value.length < 2) {
      setTracks([]);
      setError('');
      setLoading(false);
      return undefined;
    }

    let active = true;
    setLoading(true);
    setError('');
    const timer = setTimeout(() => {
      api
        .searchTracks(value)
        .then(async (data) => {
          if (!active) return;
          const found = data.tracks ?? [];
          setTracks(found);
          const media = await api.trackMedia(
            found.map((track) => ({
              id: String(track.id),
              name: track.name,
              artist: track.primary_artist,
              album: track.album,
            })),
          );
          if (active) {
            setTracks((current) =>
              current.map((track) => ({
                ...track,
                ...(media.media?.[String(track.id)] ?? {}),
              })),
            );
          }
        })
        .catch((err) => {
          if (active) setError(err.message);
        })
        .finally(() => {
          if (active) setLoading(false);
        });
    }, 240);

    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [query]);

  return (
    <section className="search-page">
      <h1>Search music</h1>
      <p className="search-page__lede">Find tracks in the catalog and preview what’s available.</p>
      <label className="search-page__field">
        <IconSearch className="search__icon" aria-hidden="true" />
        <input
          type="search"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder="Search tracks or artists"
          aria-label="Search tracks or artists"
        />
      </label>

      {error && <p className="form__error">{error}</p>}
      {loading ? (
        <VinylLoader label="Searching…" size="sm" />
      ) : query.trim().length < 2 ? (
        <p className="search-page__state">Type at least two characters to search.</p>
      ) : tracks.length === 0 ? (
        <p className="search-page__state">No tracks matched “{query}”. Try another search.</p>
      ) : (
        <div className="track-grid">
          {tracks.map((track) => (
            <TrackCard
              key={track.id}
              track={track}
              liked={likedIds.includes(String(track.id))}
              onLike={onLike}
              onPlay={onPlay}
              showReason={false}
            />
          ))}
        </div>
      )}
    </section>
  );
}
