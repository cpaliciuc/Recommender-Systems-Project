import { useCallback, useEffect, useRef, useState } from 'react';

export default function PreviewPlayer({ track, playSignal, onRefreshMedia }) {
  const audioRef = useRef(null);
  const [playing, setPlaying] = useState(false);
  const [error, setError] = useState('');
  const refreshedFor = useRef(null);
  // The play request this player has already answered. A track only starts
  // when the listener asks for it (a new playSignal); mounting again — coming
  // back to Home from Tune your taste, say — must load it paused, not play it.
  const answeredSignal = useRef(playSignal);
  // Whether the listener currently wants sound. An expired preview is only
  // retried with sound if they did; otherwise it is reloaded silently.
  const wantsPlay = useRef(false);

  useEffect(() => {
    const audio = audioRef.current;
    if (!audio || !track?.preview_url) {
      setPlaying(false);
      return undefined;
    }

    const requested = playSignal !== answeredSignal.current;
    answeredSignal.current = playSignal;
    wantsPlay.current = requested;

    audio.pause();
    audio.src = track.preview_url;
    audio.load();
    setError('');
    if (!requested) {
      setPlaying(false);
      return () => audio.pause();
    }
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
      wantsPlay.current = true;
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
      wantsPlay.current = false;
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
        setError('');
        if (wantsPlay.current) {
          await audio.play();
          setPlaying(true);
        }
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
        onEnded={() => {
          wantsPlay.current = false;
          setPlaying(false);
        }}
        onTimeUpdate={(event) => {
          if (event.currentTarget.currentTime >= 30) {
            wantsPlay.current = false;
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
