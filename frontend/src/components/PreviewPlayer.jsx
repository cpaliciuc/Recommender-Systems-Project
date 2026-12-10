import { useCallback, useEffect, useRef, useState } from 'react';

export default function PreviewPlayer({ track, playSignal, onRefreshMedia }) {
  const audioRef = useRef(null);
  const [playing, setPlaying] = useState(false);
  const [error, setError] = useState('');
  const refreshedFor = useRef(null);

  useEffect(() => {
    const audio = audioRef.current;
    if (!audio || !track?.preview_url) {
      setPlaying(false);
      return undefined;
    }

    audio.pause();
    audio.src = track.preview_url;
    audio.load();
    setError('');
    audio.play().then(
      () => setPlaying(true),
      () => {
        setPlaying(false);
        setError('Preview could not be played.');
      },
    );
    return () => audio.pause();
  }, [track?.id, track?.preview_url, playSignal]);

  function togglePlayback() {
    const audio = audioRef.current;
    if (!audio || !track?.preview_url) return;
    if (audio.paused) {
      audio.play().then(
        () => {
          setPlaying(true);
          setError('');
        },
        () => {
          setPlaying(false);
          setError('Preview could not be played.');
        },
      );
    } else {
      audio.pause();
      setPlaying(false);
    }
  }

  // Deezer's preview URLs are signed and expire after about fifteen minutes.
  // When one has expired, ask the backend for a fresh one and try again.
  const handleMediaError = useCallback(async () => {
    setPlaying(false);
    const trackId = track?.id ?? null;
    if (!track || !onRefreshMedia || refreshedFor.current === trackId) {
      setError('Preview could not be loaded.');
      return;
    }
    refreshedFor.current = trackId;
    try {
      const updated = await onRefreshMedia(track);
      const nextUrl = updated?.preview_url;
      const audio = audioRef.current;
      if (nextUrl && nextUrl !== track.preview_url && audio) {
        audio.src = nextUrl;
        audio.load();
        await audio.play();
        setPlaying(true);
        setError('');
        return;
      }
    } catch {
      /* fall through to the error message */
    }
    setError('Preview could not be loaded.');
  }, [onRefreshMedia, track]);

  return (
    <footer className="preview-player" aria-label="Preview player">
      <audio
        ref={audioRef}
        onEnded={() => setPlaying(false)}
        onTimeUpdate={(event) => {
          if (event.currentTarget.currentTime >= 30) {
            event.currentTarget.pause();
            setPlaying(false);
          }
        }}
        onError={handleMediaError}
      />
      <div className="preview-player__track">
        <div className="preview-player__cover">
          {track?.album_cover_url ? (
            <img src={track.album_cover_url} alt="" />
          ) : (
            <span>{track?.name?.slice(0, 1) || '♫'}</span>
          )}
        </div>
        <div className="preview-player__meta">
          <strong>{track?.name || 'Choose a track'}</strong>
          <span>
            {track
              ? `${track.primary_artist ?? track.artist ?? ''} · 30-second preview`
              : 'Short previews from Deezer'}
          </span>
        </div>
      </div>
      <div className="preview-player__controls">
        <button
          type="button"
          className="preview-player__toggle"
          disabled={!track?.preview_url}
          onClick={togglePlayback}
          aria-label={playing ? 'Pause preview' : 'Play preview'}
        >
          {playing ? 'Pause' : 'Play'}
        </button>
        <span role="status">
          {error || (track && !track.preview_url ? 'Preview unavailable' : '30 sec preview')}
        </span>
      </div>
      <div className="preview-player__identity">
        <span className="preview-player__label">A little vinyl, a lot of discovery</span>
      </div>
    </footer>
  );
}
