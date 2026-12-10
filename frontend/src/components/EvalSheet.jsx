import { useEffect, useState } from 'react';
import { api } from '../api';
import { IconClose } from './Icons';

export default function EvalSheet({ onClose }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState('');

  useEffect(() => {
    let alive = true;
    api
      .evaluate()
      .then((res) => {
        if (alive) setData(res);
      })
      .catch((err) => {
        if (alive) setError(err.message);
      });
    return () => {
      alive = false;
    };
  }, []);

  const personalized = data?.precision_at_10?.personalized ?? 0;
  const baseline = data?.precision_at_10?.random ?? 0;
  const lift = personalized - baseline;

  return (
    <div
      className="sheet-backdrop"
      role="dialog"
      aria-modal="true"
      aria-label="How am I doing?"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="sheet">
        <header className="sheet__head">
          <div>
            <h2 className="sheet__title">How am I doing?</h2>
            <p className="sheet__sub">
              Precision@10: how many of the top ten land on tracks you already rate.
            </p>
          </div>
          <button
            type="button"
            className="icon-btn sheet__close"
            onClick={onClose}
            aria-label="Close"
          >
            <IconClose width={15} height={15} />
          </button>
        </header>

        {error && <p className="form__error">{error}</p>}

        {!data && !error && (
          <p className="eval__note">Scoring your shelf against a random crate…</p>
        )}

        {data && (
          <>
            <div className="eval__grid">
              <div className="eval__card">
                <p className="eval__label">Your crate</p>
                <p className="eval__value eval__value--good">
                  {(personalized * 100).toFixed(0)}%
                </p>
                <div className="eval__bar">
                  <span style={{ width: `${personalized * 100}%` }} />
                </div>
              </div>

              <div className="eval__card">
                <p className="eval__label">Random crate</p>
                <p className="eval__value eval__value--base">
                  {(baseline * 100).toFixed(0)}%
                </p>
                <div className="eval__bar eval__bar--base">
                  <span style={{ width: `${baseline * 100}%` }} />
                </div>
              </div>
            </div>

            <p className="eval__note">
              Your top ten hits {lift >= 0 ? 'more' : 'fewer'} relevant tracks than a
              random pull, {Math.abs(lift * 100).toFixed(1)} percentage points{' '}
              {lift >= 0 ? 'better' : 'worse'} than chance. Relevance is measured against
              the artists you picked and the tracks you liked.
            </p>

            <div className="eval__lists">
              <div>
                <p className="eval__label" style={{ marginBottom: 8 }}>
                  Your crate
                </p>
                <ul className="eval__list">
                  {(data.personalized_tracks || []).map((name, i) => (
                    <li key={`${name}-${i}`}>{name}</li>
                  ))}
                </ul>
              </div>
              <div>
                <p className="eval__label" style={{ marginBottom: 8 }}>
                  Random crate
                </p>
                <ul className="eval__list">
                  {(data.random_tracks || []).map((name, i) => (
                    <li key={`${name}-${i}`}>{name}</li>
                  ))}
                </ul>
              </div>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
