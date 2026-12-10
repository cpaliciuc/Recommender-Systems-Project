import { IconClose, IconHeart } from './Icons';

function reasonFor(track) {
  const score = Math.round((track.score ?? 0) * 100);
  if (track.nearest_artist && track.nearest_artist !== 'dataset centroid') {
    return `Close to ${track.nearest_artist} · ${score}% match`;
  }
  return `A fresh pick for your sound · ${score}% match`;
}

export default function TrackCard({
  track,
  liked,
  onLike,
  onDislike,
  onPlay,
  showReason = true,
}) {
  const cover = track.album_cover_url;
  const canPlay = Boolean(track.preview_url);

  return (
    <article className="track-card">
      <div className="track-card__art">
        <div className="track-card__disc">
          <div className="track-card__disc-photo">
            {cover ? (
              <img src={cover} alt="" loading="lazy" />
            ) : (
              <span className="track-card__placeholder-disc">{track.name?.slice(0, 1) || '♪'}</span>
            )}
          </div>
          <div className="track-card__spindle" />
        </div>
        {onPlay && (
          <button
            type="button"
            className="track-card__play"
            disabled={!canPlay}
            onClick={() => onPlay(track)}
            aria-label={
              canPlay ? `Play 30-second preview of ${track.name}` : `No preview for ${track.name}`
            }
            title={canPlay ? 'Play 30-second preview' : 'Preview unavailable'}
          >
            <svg viewBox="0 0 24 24" aria-hidden="true">
              <path d="M8 5v14l11-7z" />
            </svg>
          </button>
        )}
      </div>
      <div className="track-card__body">
        <h3 title={track.name}>{track.name}</h3>
        <p className="track-card__artist">{track.primary_artist ?? track.artist}</p>
        {track.album && <p className="track-card__album">{track.album}</p>}
        {showReason && track.score != null && (
          <p className="track-card__reason">{reasonFor(track)}</p>
        )}
        <div className="track-card__actions">
          {onLike && (
            <button
              type="button"
              className="icon-btn icon-btn--like"
              aria-pressed={liked}
              aria-label={liked ? `Unlike ${track.name}` : `Like ${track.name}`}
              onClick={() => onLike(track)}
            >
              <IconHeart width={17} height={17} />
            </button>
          )}
          {onDislike && (
            <button
              type="button"
              className="icon-btn icon-btn--dislike"
              aria-label={`Pass on ${track.name}`}
              onClick={() => onDislike(track)}
            >
              <IconClose width={15} height={15} />
            </button>
          )}
          {!canPlay && (
            <span className="track-card__unavailable">
              {track.error || 'Preview unavailable'}
            </span>
          )}
        </div>
      </div>
    </article>
  );
}
