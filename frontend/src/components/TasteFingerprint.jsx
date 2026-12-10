import { useState } from 'react';

const AXES = [
  { key: 'danceability', label: 'Dance' },
  { key: 'energy', label: 'Energy' },
  { key: 'acousticness', label: 'Acoustic' },
  { key: 'instrumentalness', label: 'Instrumental' },
  { key: 'valence', label: 'Valence' },
  { key: 'tempo_norm', label: 'Tempo' },
];

const SIZE = 120;
const CENTER = SIZE / 2;
const RADIUS = 44;

function pointAt(index, value, radius = RADIUS) {
  const angle = (Math.PI * 2 * index) / AXES.length - Math.PI / 2;
  const r = radius * Math.max(0, Math.min(1, value ?? 0));
  return [CENTER + r * Math.cos(angle), CENTER + r * Math.sin(angle)];
}

function polygon(values) {
  if (!values || values.length !== AXES.length) return '';
  return AXES.map((_, i) => pointAt(i, values[i]).join(',')).join(' ');
}

function grid(level) {
  return AXES.map((_, i) => pointAt(i, level, RADIUS * level).join(',')).join(' ');
}

export default function TasteFingerprint({
  profile,
  baseProfile,
  likedCount,
  dislikedCount,
  identity = {},
}) {
  const [open, setOpen] = useState(false);

  const hasProfile = Array.isArray(profile) && profile.length === AXES.length;
  const hasBase = Array.isArray(baseProfile) && baseProfile.length === AXES.length;

  return (
    <div className="fingerprint">
      {open && (
        <div className="fingerprint__panel">
          <h2 className="fingerprint__title">Your taste profile</h2>
          <p className="fingerprint__sub">
            {hasProfile
              ? 'Where your profile sits after your feedback.'
              : 'Pick artists and this shape starts to form.'}
          </p>

          <div className="fingerprint__rows">
            {AXES.map((axis, i) => {
              const value = hasProfile ? profile[i] : 0;
              return (
                <div className="fingerprint__row" key={axis.key}>
                  <div>
                    <div className="fingerprint__bar">
                      <div
                        className="fingerprint__fill"
                        style={{ width: `${Math.round(value * 100)}%` }}
                      />
                    </div>
                    <span>
                      {axis.label}{' '}
                      <b style={{ fontFamily: 'var(--font-note)' }}>
                        {value.toFixed(2)}
                      </b>
                    </span>
                  </div>
                  <span>{Math.round(value * 100)}</span>
                </div>
              );
            })}
          </div>

          <div className="fingerprint__tally">
            <span>
              <b>{likedCount}</b> liked
            </span>
            <span>
              <b>{dislikedCount}</b> passed over
            </span>
          </div>

          {(identity?.name || identity?.moods?.length > 0) && (
            <div className="fingerprint__tally" style={{ flexWrap: 'wrap', gap: 8 }}>
              <span>
                <b style={{ fontSize: 13 }}>{identity.name || 'You'}</b>
                {identity.ageBand ? ` · ${identity.ageBand.replace('_', '–')}` : ''}
              </span>
              {identity.moods?.length > 0 && <span>{identity.moods.join(', ')}</span>}
            </div>
          )}

          {hasBase && (
            <p className="fingerprint__sub" style={{ marginTop: 12, marginBottom: 0 }}>
              The dashed shape is where you started, before any feedback.
            </p>
          )}
        </div>
      )}

      <button
        type="button"
        className="fingerprint__disc"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        aria-label="Your taste profile"
        title="Your taste profile"
      >
        <span className="fingerprint__label">
          <svg className="fingerprint__radar" viewBox={`0 0 ${SIZE} ${SIZE}`}>
            {[0.25, 0.5, 0.75, 1].map((level) => (
              <polygon
                key={level}
                points={grid(level)}
                fill="none"
                stroke="var(--paper-shade)"
                strokeWidth="1"
              />
            ))}
            {AXES.map((_, i) => {
              const [x, y] = pointAt(i, 1);
              return (
                <line
                  key={i}
                  x1={CENTER}
                  y1={CENTER}
                  x2={x}
                  y2={y}
                  stroke="var(--paper-shade)"
                  strokeWidth="1"
                />
              );
            })}

            {hasBase && (
              <polygon
                points={polygon(baseProfile)}
                fill="none"
                stroke="var(--ink-faint)"
                strokeWidth="1.4"
                strokeDasharray="3 2.5"
              />
            )}

            {hasProfile && (
              <polygon
                points={polygon(profile)}
                fill="rgba(196,30,58,0.22)"
                stroke="var(--red)"
                strokeWidth="2"
                strokeLinejoin="round"
              />
            )}
          </svg>
        </span>
      </button>
    </div>
  );
}
