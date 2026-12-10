import TrackCard from './TrackCard';
import VinylLoader from './VinylLoader';

export default function CollectionPage({ tracks, loading, likedIds, onLike, onPlay }) {
  return (
    <section className="collection-page">
      <header className="collection-page__header">
        <h1>Your Collection</h1>
        <p>The tracks you’ve saved by liking them.</p>
      </header>
      {loading ? (
        <VinylLoader label="Loading your collection…" />
      ) : tracks.length === 0 ? (
        <div className="state">
          <h2 className="state__title">Your collection is waiting</h2>
          <p className="state__text">
            Like a track from Home or Search and it’ll be saved here to your account.
          </p>
        </div>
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
