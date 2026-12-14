import { useEffect, useMemo, useRef, useState } from 'react';
import { api } from '../api';
import { IconClose, IconSearch } from './Icons';

function key(name) {
  return String(name).trim().toLowerCase();
}

/**
 * One artist in the taste list.
 *
 * Artists that are switched on steer the mix; the ones that are switched
 * off are remembered but left out.
 */
function TuneRow({ name, source, active, image, onToggle, onRemove }) {
  return (
    <li className={`tune-row${active ? '' : ' is-off'}`}>
      <span className="tune-row__disc" aria-hidden="true">
        {image ? <img src={image} alt="" loading="lazy" /> : <span className="tune-row__initial" />}
      </span>

      <span className="tune-row__text">
        <span className="tune-row__name">{name}</span>
        {source === 'liked' && <span className="tune-row__tag">found through a like</span>}
      </span>

      {onRemove && (
        <button
          type="button"
          className="tune-row__remove"
          onClick={() => onRemove(name)}
          aria-label={`Remove ${name} from your starting artists`}
          title="Remove from your starting artists"
        >
          <IconClose width={14} height={14} />
        </button>
      )}

      <button
        type="button"
        role="switch"
        aria-checked={active}
        className="tune-switch"
        onClick={() => onToggle(name)}
        title={active ? 'Stop this artist steering the mix' : 'Let this artist steer the mix'}
      >
        <span className="tune-switch__track">
          <span className="tune-switch__knob" />
        </span>
        <span className="tune-switch__label">{active ? 'On' : 'Off'}</span>
      </button>
    </li>
  );
}

export default function TuneTaste({
  starting = [],
  liked = [],
  excluded = [],
  busy = false,
  onSave,
  onCancel,
}) {
  const [off, setOff] = useState(() => new Set(excluded.map(key)));
  const [picked, setPicked] = useState(() => [...starting]);
  const [query, setQuery] = useState('');
  const [results, setResults] = useState([]);
  const [searching, setSearching] = useState(false);
  const [portraits, setPortraits] = useState({});
  const debounce = useRef(null);

  // Re-sync when the server sends a different set (first load).
  useEffect(() => {
    setOff(new Set(excluded.map(key)));
    setPicked((current) =>
      current.length === 0 && starting.length > 0 ? [...starting] : current,
    );
  }, [excluded, starting]);

  // Portraits for every artist on the screen, in one request.
  useEffect(() => {
    const names = [...new Set([...picked, ...liked].map((name) => name.trim()))].filter(
      Boolean,
    );
    if (!names.length) return undefined;
    let active = true;
    api
      .artistMediaBatch(names)
      .then(({ media }) => {
        if (!active) return;
        setPortraits((current) => ({ ...current, ...(media ?? {}) }));
      })
      .catch(() => {
        /* the rows fall back to an initial, which is fine */
      });
    return () => {
      active = false;
    };
  }, [picked, liked]);

  useEffect(() => {
    if (!query.trim()) {
      setResults([]);
      return undefined;
    }
    clearTimeout(debounce.current);
    debounce.current = setTimeout(async () => {
      setSearching(true);
      try {
        const data = await api.searchArtists(query.trim(), 8);
        setResults(data.artists ?? []);
      } catch {
        setResults([]);
      } finally {
        setSearching(false);
      }
    }, 220);
    return () => clearTimeout(debounce.current);
  }, [query]);

  const likedUnique = useMemo(() => {
    const seen = new Set(picked.map(key));
    return liked.filter((name) => {
      const k = key(name);
      if (seen.has(k)) return false;
      seen.add(k);
      return true;
    });
  }, [liked, picked]);

  function toggle(name) {
    const k = key(name);
    setOff((current) => {
      const next = new Set(current);
      if (next.has(k)) next.delete(k);
      else next.add(k);
      return next;
    });
  }

  function add(name) {
    setPicked((current) =>
      current.some((entry) => key(entry) === key(name)) ? current : [...current, name],
    );
    setOff((current) => {
      const next = new Set(current);
      next.delete(key(name));
      return next;
    });
    setQuery('');
    setResults([]);
  }

  function removeFromStarting(name) {
    setPicked((current) => current.filter((entry) => key(entry) !== key(name)));
  }

  const offCount = off.size;
  const onCount = picked.length + likedUnique.length - offCount;

  return (
    <section className="tune">
      <div className="wrap tune__layout">
        <header className="tune__head">
          <h1>Tune your taste</h1>
          <p>
            These artists steer your picks. Switch one off and it stops shaping the mix.
            The tracks you already saved stay in your collection.
          </p>
        </header>

        <section className="tune__section" aria-labelledby="tune-starting">
          <div className="tune__section-head">
            <h2 id="tune-starting">Starting artists</h2>
            <p>Who you told us you loved when you joined.</p>
          </div>

          {picked.length === 0 ? (
            <p className="tune__empty">
              No starting artists left. Add one below, or save to keep the mix you have.
            </p>
          ) : (
            <ul className="tune-list">
              {picked.map((name) => (
                <TuneRow
                  key={name}
                  name={name}
                  source="starting"
                  active={!off.has(key(name))}
                  image={portraits[name]?.image_url}
                  onToggle={toggle}
                  onRemove={removeFromStarting}
                />
              ))}
            </ul>
          )}
        </section>

        <section className="tune__section" aria-labelledby="tune-liked">
          <div className="tune__section-head">
            <h2 id="tune-liked">From tracks you liked</h2>
            <p>
              Artists you found through the app. The tracks you liked from them steer the
              mix; switch one off and its likes stop steering.
            </p>
          </div>

          {likedUnique.length === 0 ? (
            <p className="tune__empty">
              Nothing yet. Like a track and the artist behind it shows up here.
            </p>
          ) : (
            <ul className="tune-list">
              {likedUnique.map((name) => (
                <TuneRow
                  key={name}
                  name={name}
                  source="liked"
                  active={!off.has(key(name))}
                  image={portraits[name]?.image_url}
                  onToggle={toggle}
                />
              ))}
            </ul>
          )}
        </section>

        <section className="tune__section" aria-labelledby="tune-add">
          <div className="tune__section-head">
            <h2 id="tune-add">Add an artist</h2>
            <p>Bring in someone new. They join your starting artists straight away.</p>
          </div>

          <div className="search tune__search">
            <IconSearch className="search__icon" />
            <input
              className="field"
              type="search"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="Search artists…"
              aria-label="Search artists to add"
            />
          </div>

          {searching && <p className="tune__empty">Searching…</p>}

          {!searching && results.length > 0 && (
            <ul className="tune-list tune-list--results">
              {results.map((artist) => {
                const already = picked.some((entry) => key(entry) === key(artist.name));
                return (
                  <li className="tune-row tune-row--add" key={artist.name}>
                    <span className="tune-row__disc" aria-hidden="true">
                      {portraits[artist.name]?.image_url ? (
                        <img src={portraits[artist.name].image_url} alt="" loading="lazy" />
                      ) : (
                        <span className="tune-row__initial" />
                      )}
                    </span>
                    <span className="tune-row__text">
                      <span className="tune-row__name">{artist.name}</span>
                      <span className="tune-row__tag">
                        {artist.track_count} tracks in the catalogue
                      </span>
                    </span>
                    <button
                      type="button"
                      className="btn btn--quiet tune-row__add"
                      onClick={() => add(artist.name)}
                      disabled={already}
                    >
                      {already ? 'Added' : 'Add'}
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </section>
      </div>

      <div className="tune-bar">
        <div className="wrap tune-bar__inner">
          <p className="tune-bar__summary">
            <strong>{onCount}</strong> artist{onCount === 1 ? '' : 's'} steering your mix
            {offCount > 0 && `, ${offCount} opted out`}
          </p>
          <div className="tune-bar__buttons">
            <button type="button" className="btn btn--quiet" onClick={onCancel}>
              Cancel
            </button>
            <button
              type="button"
              className="btn btn--primary"
              onClick={() => onSave(picked, [...off])}
              disabled={busy}
            >
              {busy ? 'Saving…' : 'Save changes'}
            </button>
          </div>
        </div>
      </div>
    </section>
  );
}
