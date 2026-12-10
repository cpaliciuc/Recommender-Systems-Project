import { useEffect, useMemo, useRef, useState } from 'react';
import { api } from '../api';
import { IconCheck, IconSearch } from './Icons';

const MIN_PICKS = 1;
const RECOMMENDED_PICKS = 5;

function VinylBubble({ artist, selected, onToggle }) {
  const [photo, setPhoto] = useState(artist.image_url || artist.artist_image_url || '');
  const [photoError, setPhotoError] = useState('');
  const imageRef = useRef(null);

  useEffect(() => {
    if (photo || !imageRef.current) return undefined;
    let active = true;
    const node = imageRef.current;
    const loadImage = () => {
      api
        .artistMedia(artist.name)
        .then((media) => {
          if (!active) return;
          if (media.image_url) {
            setPhoto(media.image_url);
          } else {
            setPhotoError(media.error || 'Artwork unavailable.');
          }
        })
        .catch((error) => {
          if (active) setPhotoError(error.message);
        });
    };

    if (!('IntersectionObserver' in window)) {
      loadImage();
      return () => {
        active = false;
      };
    }

    const observer = new IntersectionObserver(
      ([entry]) => {
        if (!entry.isIntersecting) return;
        observer.disconnect();
        loadImage();
      },
      { rootMargin: '120px' },
    );
    observer.observe(node);
    return () => {
      active = false;
      observer.disconnect();
    };
  }, [artist.name, photo]);

  return (
    <button
      type="button"
      className="bubble"
      aria-pressed={selected}
      onClick={() => onToggle(artist.name)}
      title={artist.name}
    >
      <span className="bubble__disc">
        <span className="bubble__ring" />
        {photo ? (
          <div className="bubble__photo">
            <img src={photo} alt="" loading="lazy" />
          </div>
        ) : (
          <span className="bubble__photo bubble__photo--fallback" ref={imageRef}>
            {artist.name.slice(0, 1)}
          </span>
        )}
        <span className="bubble__spindle" />
        <span className="bubble__check">
          <IconCheck width={14} height={14} />
        </span>
      </span>
      <span className="bubble__name">{artist.name}</span>
      <span className="bubble__meta" title={photoError || undefined}>
        {photoError
          ? 'Artwork unavailable'
          : `${artist.track_count} ${artist.track_count === 1 ? 'track' : 'tracks'}`}
      </span>
    </button>
  );
}

function SkeletonCrate() {
  return (
    <div className="crate" aria-hidden="true">
      {Array.from({ length: 12 }).map((_, i) => (
        <div key={i} style={{ display: 'grid', justifyItems: 'center', gap: 12 }}>
          <div className="skel skel--bubble" />
          <div className="skel skel--line" style={{ width: '70%' }} />
        </div>
      ))}
    </div>
  );
}

export default function ArtistSelect({
  selected,
  onChange,
  onSubmit,
  onCancel,
  busy,
  starters = [],
  identity = {},
}) {
  const [query, setQuery] = useState('');
  const [artists, setArtists] = useState([]);
  const [loading, setLoading] = useState(true);
  const [presetBusy, setPresetBusy] = useState(false);
  const [error, setError] = useState('');
  const debounce = useRef(null);

  async function load(q) {
    try {
      setError('');
      const data = q
        ? await api.searchArtists(q, 36)
        : await api.popularArtists(36);
      let list = data.artists || [];

      // Artists shaped by the signup mood lead the crate
      if (!q && starters.length) {
        const details = await Promise.all(
          starters.map((name) =>
            api
              .searchArtists(name, 1)
              .then((res) => res.artists?.[0])
              .catch(() => null),
          ),
        );
        const extras = details.filter(Boolean);
        const seen = new Set(extras.map((a) => a.name));
        list = [...extras, ...list.filter((a) => !seen.has(a.name))];
      }

      setArtists(list);
    } catch (err) {
      setError(err.message);
      setArtists([]);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    clearTimeout(debounce.current);
    debounce.current = setTimeout(() => load(query.trim()), 220);
    return () => clearTimeout(debounce.current);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [query, starters]);

  function toggle(name) {
    const next = selected.includes(name)
      ? selected.filter((a) => a !== name)
      : [...selected, name];
    onChange(next);
  }

  async function applyPreset(kind) {
    setPresetBusy(true);
    try {
      const data = await api.presets(kind);
      if (data.artists?.length) {
        onChange(data.artists);
        setQuery('');
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setPresetBusy(false);
    }
  }

  const selectedMeta = useMemo(() => {
    const map = new Map(artists.map((a) => [a.name, a]));
    return selected.map((name) => map.get(name)).filter(Boolean);
  }, [selected, artists]);

  return (
    <section className="select">
      <div className="wrap">
        <header className="select__head">
          <div>
            <h1 className="select__title">Who do you already love?</h1>
            <p className="select__lede">
              {identity?.name ? (
                <>
                  Nice to meet you, <strong>{identity.name}</strong>. We’ll read the shape
                  of their sound and find music that sits beside them. Three to five is
                  ideal. One is plenty to start.
                </>
              ) : (
                <>
                  We’ll read the shape of their sound and find music that sits beside
                  them. Three to five is ideal. One is plenty to start.
                </>
              )}
            </p>
          </div>

          <div className="select__step">
            <span className="select__step-count">{selected.length}</span>
            <span className="select__step-label">
              {selected.length === 1 ? 'artist picked' : 'artists picked'}
            </span>
          </div>
        </header>

        <div className="select__bar">
          <div className="search select__search">
            <IconSearch className="search__icon" />
            <input
              className="field"
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search artists…"
              aria-label="Search artists"
            />
          </div>

          <div className="chips">
            <button
              type="button"
              className="chip"
              disabled={presetBusy}
              onClick={() => applyPreset('calm')}
              title="Artists with lower energy, for a softer starting point"
            >
              Calm
            </button>
            <button
              type="button"
              className="chip"
              disabled={presetBusy}
              onClick={() => applyPreset('surprise')}
              title="Artists spread across energy and tempo"
            >
              Surprise me
            </button>
          </div>
        </div>

        {error && <p className="form__error">{error}</p>}

        {loading ? (
          <SkeletonCrate />
        ) : artists.length === 0 ? (
          <div className="state">
            <h2 className="state__title">No artist found</h2>
            <p className="state__text">
              No artist matched “{query}”. Try a shorter name. Part of a band, or the
              artist without “feat.”, works best.
            </p>
          </div>
        ) : (
          <div className="crate">
            {artists.map((artist) => (
              <VinylBubble
                key={artist.name}
                artist={artist}
                selected={selected.includes(artist.name)}
                onToggle={toggle}
              />
            ))}
          </div>
        )}
      </div>

      {selected.length > 0 ? (
        <div className="tray">
          <div className="wrap tray__inner">
            <span className="tray__label">Starting artists:</span>

            <div className="tray__picks">
              {selected.map((name) => {
                const meta = selectedMeta.find((m) => m.name === name);
                return (
                  <span className="pick" key={name}>
                    {meta?.image_url ? (
                      <img className="pick__photo" src={meta.image_url} alt="" />
                    ) : (
                      <span className="pick__photo" />
                    )}
                    {name}
                    <button
                      type="button"
                      className="pick__x"
                      onClick={() => toggle(name)}
                      aria-label={`Remove ${name}`}
                    >
                      ×
                    </button>
                  </span>
                );
              })}
            </div>

            <button
              className="btn btn--primary"
              type="button"
              onClick={onSubmit}
              disabled={selected.length < MIN_PICKS || busy}
            >
              {busy ? 'Building your Home…' : 'Build my Home'}
            </button>
          </div>
        </div>
      ) : (
        // Every artist was removed. Without this the listener is stranded:
        // the submit button lives in the tray, and the nav is hidden here.
        onCancel && (
          <div className="tray">
            <div className="wrap tray__inner">
              <span className="tray__label">
                Pick at least one artist to keep your Home tuned.
              </span>
              <button className="btn btn--quiet" type="button" onClick={onCancel}>
                Back to my Home
              </button>
            </div>
          </div>
        )
      )}

      {selected.length > RECOMMENDED_PICKS && (
        <p className="wrap note" style={{ marginTop: 12, fontSize: 12 }}>
          More than five is fine, but the mix gets noisier.
        </p>
      )}
    </section>
  );
}
