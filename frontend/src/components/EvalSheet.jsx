import { useCallback, useEffect, useState } from 'react';
import { api } from '../api';
import { IconClose, IconHeart } from './Icons';

const percent = (value) => `${Math.round((value ?? 0) * 100)}%`;

/**
 * The listener study behind Precision@10.
 *
 * Twenty tracks arrive shuffled: the ten the recommender picked for this
 * listener and ten drawn at random from the same catalogue. The participant
 * marks the ones they would keep without knowing which list a track came
 * from; only after scoring does the sheet reveal the two lists.
 */
export default function EvalSheet({ onClose }) {
  const [round, setRound] = useState(null);
  const [marked, setMarked] = useState([]);
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const loadRound = useCallback(async () => {
    setRound(null);
    setMarked([]);
    setResult(null);
    setError('');
    try {
      setRound(await api.evaluationRound());
    } catch (err) {
      setError(`Could not prepare the test: ${err.message}`);
    }
  }, []);

  useEffect(() => {
    loadRound();
  }, [loadRound]);

  function toggle(id) {
    setMarked((current) =>
      current.includes(id) ? current.filter((item) => item !== id) : [...current, id],
    );
  }

  const items = round?.items ?? [];
  const idsFrom = (source) => items.filter((item) => item.source === source).map((item) => item.id);

  async function score() {
    setBusy(true);
    setError('');
    try {
      setResult(await api.submitEvaluation(idsFrom('personalized'), idsFrom('random'), marked));
    } catch (err) {
      setError(`Could not save your answers: ${err.message}`);
    } finally {
      setBusy(false);
    }
  }

  const personal = result?.precision_at_10?.personalized ?? 0;
  const random = result?.precision_at_10?.random ?? 0;
  const summary = result?.summary;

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
              {result
                ? 'Precision@10: the share of each list you marked as a keeper.'
                : 'A blind test. Ten of these were picked for you, ten were pulled at random. Mark every track you would keep.'}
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

        {error && (
          <div className="study__error">
            <p className="form__error">{error}</p>
            <button type="button" className="btn btn--quiet" onClick={result ? score : loadRound}>
              Try again
            </button>
          </div>
        )}

        {!round && !error && <p className="eval__note">Pulling twenty tracks from the crate…</p>}

        {round && !result && (
          <>
            <ul className="study__list">
              {items.map((item) => {
                const on = marked.includes(item.id);
                return (
                  <li key={item.id}>
                    <button
                      type="button"
                      className="study__item"
                      aria-pressed={on}
                      onClick={() => toggle(item.id)}
                    >
                      <span className="study__text">
                        <span className="study__name">{item.name}</span>
                        <span className="study__artist">{item.primary_artist}</span>
                      </span>
                      <IconHeart width={16} height={16} className="study__heart" />
                    </button>
                  </li>
                );
              })}
            </ul>

            <div className="study__footer">
              <p className="study__count">
                {marked.length} of {items.length} marked
              </p>
              <button type="button" className="btn btn--primary" disabled={busy} onClick={score}>
                {busy ? 'Scoring…' : 'Score both lists'}
              </button>
            </div>
          </>
        )}

        {result && (
          <>
            <div className="eval__grid">
              <div className="eval__card">
                <p className="eval__label">Picked for you</p>
                <p className="eval__value eval__value--good">{percent(personal)}</p>
                <div className="eval__bar">
                  <span style={{ width: percent(personal) }} />
                </div>
              </div>
              <div className="eval__card">
                <p className="eval__label">Random crate</p>
                <p className="eval__value eval__value--base">{percent(random)}</p>
                <div className="eval__bar eval__bar--base">
                  <span style={{ width: percent(random) }} />
                </div>
              </div>
            </div>

            {summary && (
              <p className="eval__note">
                Across {summary.participants} {summary.participants === 1 ? 'listener' : 'listeners'}{' '}
                and {summary.evaluations} {summary.evaluations === 1 ? 'test' : 'tests'}:{' '}
                {percent(summary.mean_personalized)} for the personal list,{' '}
                {percent(summary.mean_random)} for the random one.
              </p>
            )}

            <div className="eval__lists">
              {[
                ['Picked for you', 'personalized'],
                ['Random crate', 'random'],
              ].map(([label, source]) => (
                <div key={source}>
                  <p className="eval__label study__list-label">{label}</p>
                  <ul className="eval__list">
                    {items
                      .filter((item) => item.source === source)
                      .map((item) => (
                        <li key={item.id} className={marked.includes(item.id) ? 'is-hit' : ''}>
                          {item.name} — {item.primary_artist}
                        </li>
                      ))}
                  </ul>
                </div>
              ))}
            </div>

            <div className="study__footer study__footer--static">
              <p className="study__count">Highlighted tracks are the ones you kept.</p>
              <button type="button" className="btn btn--quiet" onClick={loadRound}>
                Run another test
              </button>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
