import TrackCard from './TrackCard';

function TrackSkeleton() {
  return (
    <div className="track-card track-card--skeleton" aria-hidden="true">
      <div className="skel skel--cover" />
      <div className="skel skel--line" />
      <div className="skel skel--line" />
    </div>
  );
}

export default function Home({
  tracks,
  loading,
  likedIds,
  dismissed,
  deepCuts,
  displayName,
  onToggleDeepCuts,
  onLike,
  onDislike,
  onPlay,
  onEditTaste,
}) {
  // Liked tracks move to the collection and passed tracks are gone - neither
  // belongs back in the feed.
  const visible = tracks.filter(
    (track) =>
      !dismissed.includes(String(track.id)) && !likedIds.includes(String(track.id)),
  );

  return (
    <section className="home-page">
      <header className="home-page__header">
        <div>
          <h1>{displayName ? `Good to see you, ${displayName}` : 'Your next favorite is here'}</h1>
          <p>New music, picked for the sound you already love.</p>
        </div>
        <div className="home-page__actions">
          <button type="button" className="btn btn--quiet" onClick={onEditTaste}>
            Tune your taste
          </button>
        </div>
      </header>

      <section className="discovery-section" aria-labelledby="picked-heading">
        <div className="discovery-section__head">
          <div>
            <h2 id="picked-heading">Picked for your sound</h2>
            <p>Every track comes with a reason. Like or pass and the mix updates right away.</p>
          </div>
          <div className="discovery-section__tools">
            <button
              type="button"
              className="toggle"
              aria-pressed={deepCuts}
              onClick={onToggleDeepCuts}
            >
              <span className="toggle__track">
                <span className="toggle__dot" />
              </span>
              <span className="toggle__label">
                Deep cuts
                <span className="toggle__hint">find the long tail</span>
              </span>
            </button>
          </div>
        </div>

        {loading ? (
          <div className="track-grid">
            {Array.from({ length: 8 }).map((_, index) => (
              <TrackSkeleton key={index} />
            ))}
          </div>
        ) : visible.length === 0 ? (
          <div className="state">
            <h2 className="state__title">No picks left in this mix</h2>
            <p className="state__text">
              Everything close to your sound has been liked or passed. Add or switch artists
              to open up new ground.
            </p>
            <button type="button" className="btn btn--primary" onClick={onEditTaste}>
              Tune your taste
            </button>
          </div>
        ) : (
          <div className="track-grid">
            {visible.map((track) => (
              <TrackCard
                key={track.id}
                track={track}
                liked={likedIds.includes(String(track.id))}
                onLike={onLike}
                onDislike={onDislike}
                onPlay={onPlay}
              />
            ))}
          </div>
        )}
      </section>

    </section>
  );
}
