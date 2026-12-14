import { useCallback, useEffect, useRef, useState } from 'react';
import { Navigate, NavLink, Route, Routes, useLocation, useNavigate } from 'react-router-dom';
import { api } from './api';
import { auth } from './supabase';
import AuthScreen from './components/AuthScreen';
import ArtistSelect from './components/ArtistSelect';
import CollectionPage from './components/CollectionPage';
import EvalSheet from './components/EvalSheet';
import Home from './components/Home';
import PreviewPlayer from './components/PreviewPlayer';
import ProfileMenu from './components/ProfileMenu';
import SearchPage from './components/SearchPage';
import TasteFingerprint from './components/TasteFingerprint';
import TuneTaste from './components/TuneTaste';
import VinylLoader from './components/VinylLoader';
import { IconHeart, IconSearch, IconRecord } from './components/Icons';

function chunks(items, size) {
  const result = [];
  for (let index = 0; index < items.length; index += size) {
    result.push(items.slice(index, index + size));
  }
  return result;
}

export default function App() {
  const [user, setUser] = useState(null);
  const [booting, setBooting] = useState(true);
  const location = useLocation();
  const navigate = useNavigate();
  const view = location.pathname === '/' ? 'home' : location.pathname.slice(1);
  const [selected, setSelected] = useState([]);
  const [tracks, setTracks] = useState([]);
  const [collectionTracks, setCollectionTracks] = useState([]);
  const [likedIds, setLikedIds] = useState([]);
  const [dismissed, setDismissed] = useState([]);
  const [deepCuts, setDeepCuts] = useState(false);
  const [profile, setProfile] = useState(null);
  const [baseProfile, setBaseProfile] = useState(null);
  const [counts, setCounts] = useState({ liked: 0, disliked: 0 });
  const [loading, setLoading] = useState(false);
  const [collectionLoading, setCollectionLoading] = useState(false);
  const [error, setError] = useState('');
  const [showEval, setShowEval] = useState(false);
  const [starters, setStarters] = useState([]);
  const [hasSavedArtists, setHasSavedArtists] = useState(false);
  const [tuneArtists, setTuneArtists] = useState({
    starting: [],
    liked: [],
    excluded: [],
  });
  const [identity, setIdentity] = useState({ name: null, ageBand: null, moods: [] });
  const [playerTrack, setPlayerTrack] = useState(null);
  const [playSignal, setPlaySignal] = useState(0);

  const userId = user?.id;

  // `useNavigate()` returns a new function identity whenever the pathname
  // changes (React Router memoises it on the current location), and Supabase
  // hands back a fresh user object on every auth event. Putting either in a
  // dependency array makes an effect re-run on every navigation, which is
  // exactly what the restore effect below must not do — it blanks the whole
  // app back to the loading screen. These refs give the effect stable inputs.
  const navigateRef = useRef(navigate);
  const userRef = useRef(user);

  useEffect(() => {
    navigateRef.current = navigate;
    userRef.current = user;
  });

  useEffect(() => {
    let mounted = true;
    auth
      .currentUser()
      .then((currentUser) => {
        if (!mounted) return;
        setUser(currentUser);
        if (!currentUser) setBooting(false);
      })
      .catch((err) => {
        if (!mounted) return;
        setError(err.message);
        setBooting(false);
      });
    return () => {
      mounted = false;
    };
  }, []);

  // The access token is what the backend verifies, so every API call after
  // sign-in must carry it. The API client reads it per request, so there is
  // nothing to keep in sync here.
  useEffect(() => {
    return auth.onChange((currentUser) => {
      setUser(currentUser);
      if (!currentUser) {
        navigate('/home');
        setSelected([]);
        setTracks([]);
        setCollectionTracks([]);
        setLikedIds([]);
        setDismissed([]);
        setProfile(null);
        setBaseProfile(null);
        setPlayerTrack(null);
      }
    });
  }, [navigate]);

  const loadTrackMedia = useCallback(async (items) => {
    for (const batch of chunks(items, 30)) {
      const { media } = await api.trackMedia(
        batch.map((track) => ({
          id: String(track.id),
          name: track.name,
          artist: track.primary_artist ?? track.artist ?? '',
          album: track.album ?? '',
        })),
      );
      const byId = media ?? {};
      setTracks((current) =>
        current.map((track) => ({
          ...track,
          ...(byId[String(track.id)] ?? {}),
        })),
      );
      setCollectionTracks((current) =>
        current.map((track) => ({
          ...track,
          ...(byId[String(track.id)] ?? {}),
        })),
      );
    }
  }, []);

  const refreshTrackMedia = useCallback(async (track) => {
    const id = String(track.id);
    const { media } = await api.trackMedia([
      {
        id,
        name: track.name,
        artist: track.primary_artist ?? track.artist ?? '',
        album: track.album ?? '',
      },
    ]);
    const update = media?.[id];
    if (!update) return null;
    const merge = (item) => (String(item.id) === id ? { ...item, ...update } : item);
    setTracks((current) => current.map(merge));
    setCollectionTracks((current) => current.map(merge));
    return update;
  }, []);

  // `quiet` refreshes the feed in place, without skeletons: feedback updates
  // the picks straight away, and flashing the whole grid on every like would
  // hide the change it is meant to show.
  const runRecommend = useCallback(
    async (artists, deep, { quiet = false } = {}) => {
      if (!userId) return;
      if (!quiet) setLoading(true);
      setError('');
      try {
        const data = await api.recommend(artists, deep);
        const recommendations = data.recommendations ?? [];
        // Tracks that stay in the feed keep the artwork and preview they
        // already have, so they do not blink while media reloads.
        setTracks((current) => {
          const known = new Map(current.map((track) => [String(track.id), track]));
          return recommendations.map((track) => {
            const previous = known.get(String(track.id));
            if (!previous) return track;
            const media = {};
            for (const key of ['album_cover_url', 'artist_image_url', 'preview_url']) {
              if (previous[key]) media[key] = previous[key];
            }
            return { ...track, ...media };
          });
        });
        loadTrackMedia(recommendations).catch((err) => setError(err.message));
      } catch (err) {
        setError(err.message);
      } finally {
        if (!quiet) setLoading(false);
      }
    },
    [loadTrackMedia, userId],
  );

  useEffect(() => {
    if (!userId) return undefined;
    let active = true;

    async function restoreFromDatabase() {
      setBooting(true);
      setError('');
      try {
        // The backend owns the database, so a reload is just a read: there
        // is no mirror to rebuild and no restore call to make.
        const saved = await api.listenerState();
        const metadata = userRef.current?.user_metadata ?? {};
        const savedProfile = saved.profile ?? {};
        const restoredIdentity = {
          display_name: savedProfile.display_name ?? metadata.display_name ?? null,
          age_band: savedProfile.age_band ?? metadata.age_band ?? null,
          moods: savedProfile.moods ?? metadata.moods ?? [],
        };

        const bootstrap = await api.bootstrap(restoredIdentity);
        const savedArtists = saved.session?.selected_artists ?? [];
        const savedDeepCuts = saved.session?.deep_cuts ?? false;
        const taste = saved.taste;
        const restoredBase = taste?.base_vector ?? bootstrap.profile ?? null;
        const restoredProfile = taste?.vector ?? restoredBase;
        const likes = (saved.feedback ?? [])
          .filter((entry) => entry.action === 'like')
          .map((entry) => String(entry.track_id));
        const dislikes = (saved.feedback ?? [])
          .filter((entry) => entry.action === 'dislike')
          .map((entry) => String(entry.track_id));

        if (!active) return;
        setIdentity({
          name: restoredIdentity.display_name,
          ageBand: restoredIdentity.age_band,
          moods: restoredIdentity.moods,
        });
        setStarters(bootstrap.starters ?? []);
        setSelected(savedArtists);
        setHasSavedArtists(savedArtists.length > 0);
        setDeepCuts(savedDeepCuts);
        setProfile(restoredProfile);
        setBaseProfile(restoredBase);
        setLikedIds(likes);
        setDismissed(dislikes);
        setCounts({ liked: likes.length, disliked: dislikes.length });
        navigateRef.current(savedArtists.length ? '/home' : '/onboarding', { replace: true });

        if (savedArtists.length) {
          try {
            const recommendations = await api.recommend(savedArtists, savedDeepCuts);
            const initialTracks = recommendations.recommendations ?? [];
            if (active) {
              setTracks(initialTracks);
              loadTrackMedia(initialTracks).catch((err) => {
                if (active) setError(err.message);
              });
            }
          } catch (err) {
            if (active) setError(err.message);
          }
        }
      } catch (err) {
        if (active) setError(`Could not load your saved data: ${err.message}`);
      } finally {
        if (active) setBooting(false);
      }
    }

    restoreFromDatabase();
    return () => {
      active = false;
    };
    // Only the listener id may retrigger this effect. `navigate` and `user`
    // change identity on every navigation and every auth event, and relying
    // on them here re-ran the whole restore (and blanked the UI) each time.
  }, [loadTrackMedia, userId]);

  useEffect(() => {
    if (view !== 'collection' || !userId) return undefined;
    let active = true;

    async function refreshCollection() {
      setCollectionLoading(true);
      setError('');
      try {
        const result = await api.collection();
        const saved = result.tracks ?? [];
        const groups = chunks(saved.map((entry) => String(entry.track_id)), 100);
        const found = [];
        for (const group of groups) {
          const result = await api.tracksByIds(group);
          found.push(...(result.tracks ?? []));
        }
        const fallback = new Map(
          saved.map((entry) => [
            String(entry.track_id),
            {
              id: String(entry.track_id),
              name: entry.track_name ?? 'Unknown track',
              primary_artist: entry.artist ?? 'Unknown artist',
            },
          ]),
        );
        const byId = new Map(found.map((track) => [String(track.id), track]));
        const collection = saved.map(
          (entry) => byId.get(String(entry.track_id)) ?? fallback.get(String(entry.track_id)),
        );
        if (!active) return;
        setCollectionTracks(collection);
        loadTrackMedia(collection).catch((err) => {
          if (active) setError(err.message);
        });
      } catch (err) {
        if (active) setError(err.message);
      } finally {
        if (active) setCollectionLoading(false);
      }
    }

    refreshCollection();
    return () => {
      active = false;
    };
  }, [loadTrackMedia, likedIds, userId, view]);

  useEffect(() => {
    if (view !== 'tune' || !userId) return undefined;
    let active = true;

    api
      .tasteArtists()
      .then((data) => {
        if (!active) return;
        setTuneArtists({
          starting: data.starting ?? [],
          liked: data.liked ?? [],
          excluded: data.excluded ?? [],
        });
      })
      .catch((err) => {
        if (active) setError(err.message);
      });

    return () => {
      active = false;
    };
  }, [userId, view]);

  async function handleSubmit() {
    if (!selected.length || !userId) return;
    setLoading(true);
    setError('');
    try {
      const result = await api.selectArtists(selected);
      setProfile(result.profile);
      setBaseProfile(result.base_profile);
      navigate('/home');
      await runRecommend(selected, deepCuts);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  async function handleLike(track) {
    if (!userId) return;
    const id = String(track.id);
    const alreadyLiked = likedIds.includes(id);
    const wasDisliked = dismissed.includes(id);
    setError('');
    try {
      const result = await api.feedback(
        id,
        alreadyLiked ? 'unlike' : 'like',
        track.name,
        track.primary_artist ?? track.artist,
      );
      if (result.profile) setProfile(result.profile);
      setLikedIds((current) =>
        alreadyLiked ? current.filter((value) => value !== id) : [...current, id],
      );
      if (wasDisliked) setDismissed((current) => current.filter((value) => value !== id));
      setCounts((current) => ({
        liked: current.liked + (alreadyLiked ? -1 : 1),
        disliked: current.disliked - (wasDisliked ? 1 : 0),
      }));
      // The taste profile just moved, so pull a fresh set of picks shaped by
      // it. The liked track is excluded server-side and leaves the feed here.
      await runRecommend(selected, deepCuts, { quiet: true });
    } catch (err) {
      setError(`Could not save your feedback: ${err.message}`);
    }
  }

  async function handleDislike(track) {
    if (!userId) return;
    const id = String(track.id);
    if (dismissed.includes(id)) return;
    const wasLiked = likedIds.includes(id);
    setError('');
    try {
      await api.feedback(id, 'dislike', track.name, track.primary_artist ?? track.artist);
      setDismissed((current) => [...current, id]);
      setLikedIds((current) => current.filter((value) => value !== id));
      setCounts((current) => ({
        liked: current.liked - (wasLiked ? 1 : 0),
        disliked: current.disliked + 1,
      }));
      // The passed track is gone; fill the gap with picks that fit better.
      await runRecommend(selected, deepCuts, { quiet: true });
    } catch (err) {
      setError(`Could not save your feedback: ${err.message}`);
    }
  }

  async function handleToggleDeepCuts() {
    const next = !deepCuts;
    setDeepCuts(next);
    try {
      await api.saveSession(selected, next);
      await runRecommend(selected, next);
    } catch (err) {
      setError(err.message);
    }
  }

  function handlePlay(track) {
    if (!track.preview_url) return;
    setPlayerTrack(track);
    setPlaySignal((signal) => signal + 1);
  }

  async function handleSaveTune(artists, excludedArtists) {
    if (!userId) return;
    setLoading(true);
    setError('');
    try {
      const result = await api.saveTasteArtists(artists, excludedArtists);
      setSelected(artists);
      setHasSavedArtists(artists.length > 0);
      setTuneArtists({
        starting: artists,
        liked: tuneArtists.liked,
        excluded: excludedArtists,
      });
      if (result.profile) setProfile(result.profile);
      if (result.base_profile) setBaseProfile(result.base_profile);
      navigate('/home');
      await runRecommend(artists, deepCuts);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  const homePage = selected.length ? (
    <Home
      tracks={tracks}
      loading={loading}
      likedIds={likedIds}
      dismissed={dismissed}
      deepCuts={deepCuts}
      displayName={identity.name}
      onToggleDeepCuts={handleToggleDeepCuts}
      onLike={handleLike}
      onDislike={handleDislike}
      onPlay={handlePlay}
      onEditTaste={() => navigate('/tune')}
    />
  ) : (
    <Navigate to="/onboarding" replace />
  );
  const searchPage = selected.length ? (
    <SearchPage onPlay={handlePlay} onLike={handleLike} likedIds={likedIds} />
  ) : (
    <Navigate to="/onboarding" replace />
  );
  const collectionPage = selected.length ? (
    <CollectionPage
      tracks={collectionTracks}
      loading={collectionLoading}
      likedIds={likedIds}
      onLike={handleLike}
      onPlay={handlePlay}
    />
  ) : (
    <Navigate to="/onboarding" replace />
  );
  const tunePage = (
    <TuneTaste
      starting={tuneArtists.starting}
      liked={tuneArtists.liked}
      excluded={tuneArtists.excluded}
      busy={loading}
      onSave={handleSaveTune}
      onCancel={() => navigate('/home')}
    />
  );

  if (booting) {
    return (
      <div className="shell">
        <div className="boot-screen">
          <VinylLoader label="Loading your saved music…" size="lg" />
        </div>
      </div>
    );
  }

  if (!user) return <AuthScreen onSignedIn={setUser} />;

  return (
    <div className="shell">
      <header className="topbar">
        <div className="wrap topbar__inner">
          <div className="topbar__lead">
            <button
              type="button"
              className="brand"
              onClick={() => navigate(hasSavedArtists ? '/home' : '/onboarding')}
            >
              <span className="brand__disc" />
              <span>
                <span className="brand__name">Vinyl Crate</span>
                <span className="brand__sub">music that finds its way to you</span>
              </span>
            </button>
          </div>

          {view !== 'onboarding' && (
            <nav className="app-nav" aria-label="Main navigation">
              <NavLink
                to="/home"
                className={({ isActive }) =>
                  `app-nav__item${isActive ? ' is-active' : ''}`
                }
              >
                <IconRecord width={17} height={17} />
                Home
              </NavLink>
              <NavLink
                to="/search"
                className={({ isActive }) =>
                  `app-nav__item${isActive ? ' is-active' : ''}`
                }
              >
                <IconSearch width={17} height={17} />
                Search
              </NavLink>
              <NavLink
                to="/collection"
                className={({ isActive }) =>
                  `app-nav__item${isActive ? ' is-active' : ''}`
                }
              >
                <IconHeart width={17} height={17} />
                Your Collection
              </NavLink>
            </nav>
          )}

          <div className="topbar__tools">
            <ProfileMenu
              name={identity.name || ''}
              email={user?.email || ''}
              onOpenEval={() => setShowEval(true)}
              onEditTaste={() => navigate('/tune')}
              onSignOut={() => auth.signOut()}
            />
          </div>
        </div>
      </header>

      {error && (
        <div className="wrap app-error" role="alert">
          <p className="form__error">{error}</p>
        </div>
      )}

      <main className="app-content">
        <Routes>
          <Route
            path="/onboarding"
            element={
              <ArtistSelect
                selected={selected}
                onChange={setSelected}
                onSubmit={handleSubmit}
                onCancel={() => navigate('/home')}
                busy={loading}
                starters={starters}
                identity={identity}
              />
            }
          />
          <Route
            path="/home"
            element={homePage}
          />
          <Route path="/search" element={searchPage} />
          <Route path="/collection" element={collectionPage} />
          <Route path="/tune" element={tunePage} />
          <Route
            path="/"
            element={
              <Navigate
                to={selected.length ? '/home' : '/onboarding'}
                replace
              />
            }
          />
          <Route
            path="*"
            element={
              <Navigate
                to={selected.length ? '/home' : '/onboarding'}
                replace
              />
            }
          />
        </Routes>
      </main>

      {view === 'home' && (
        <TasteFingerprint
          profile={profile}
          baseProfile={baseProfile}
          likedCount={counts.liked}
          dislikedCount={counts.disliked}
          identity={identity}
        />
      )}

      {view !== 'onboarding' && view !== 'tune' && (
        <PreviewPlayer
          track={playerTrack}
          playSignal={playSignal}
          onRefreshMedia={refreshTrackMedia}
        />
      )}

      {showEval && (
        <EvalSheet onClose={() => setShowEval(false)} />
      )}
    </div>
  );
}
