import { useState } from 'react';
import { auth, isSupabaseConfigured } from '../supabase';

const AGE_BANDS = [
  { value: 'under_18', label: 'Under 18' },
  { value: '18_24', label: '18 – 24' },
  { value: '25_34', label: '25 – 34' },
  { value: '35_44', label: '35 – 44' },
  { value: '45_plus', label: '45+' },
];

const MOODS = [
  { value: 'calm', label: 'Calm' },
  { value: 'energetic', label: 'Energetic' },
  { value: 'warm', label: 'Warm' },
  { value: 'melancholy', label: 'Melancholy' },
  { value: 'focused', label: 'Focused' },
  { value: 'night', label: 'Late night' },
];

export default function AuthScreen({ onSignedIn }) {
  const [mode, setMode] = useState('signin');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [displayName, setDisplayName] = useState('');
  const [ageBand, setAgeBand] = useState('25_34');
  const [moods, setMoods] = useState([]);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState('');

  const isSignUp = mode === 'signup';

  function toggleMood(value) {
    setMoods((current) =>
      current.includes(value)
        ? current.filter((m) => m !== value)
        : [...current, value],
    );
  }

  async function handleSubmit(event) {
    event.preventDefault();
    setError('');
    setNotice('');
    setBusy(true);

    try {
      if (isSignUp) {
        const { data } = await auth.signUp(email, password, {
          display_name: displayName.trim(),
          age_band: ageBand,
          moods,
        });
        if (data?.session) {
          onSignedIn(data.user);
        } else {
          setNotice('Account created. Check your inbox to confirm, then sign in.');
          setMode('signin');
        }
      } else {
        const { data } = await auth.signIn(email, password);
        onSignedIn(data.user);
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="auth">
      <aside className="auth__poster">
        <div className="auth__stamp">Find your next favorite</div>

        <div>
          <p className="auth__kicker">Vinyl Crate</p>
          <h1 className="auth__headline">
            Dig for music that <em>sounds like you</em>.
          </h1>
          <p className="auth__blurb">
            Pick a few artists you already love. We read their sound, tempo, energy,
            brightness and mood, then find new tracks that sit right next to them.
          </p>
        </div>

        <p className="auth__blurb" style={{ marginTop: 0 }}>
          No listening history needed. Every recommendation tells you why it showed up.
        </p>
      </aside>

      <main className="auth__panel">
        <div className="auth__card">
          <h2 className="auth__title">
            {isSignUp ? 'Create your account' : 'Welcome back'}
          </h2>
          <p className="auth__sub">
            {isSignUp
              ? 'Choose your starting artists once, then come back to a feed made for you.'
              : 'Your artists, taste, and saved tracks are waiting.'}
          </p>

          {!isSupabaseConfigured && (
            <div className="form__error">
              Supabase isn’t configured. Copy <code>frontend/.env.example</code> to{' '}
              <code>frontend/.env</code> and fill in your project URL and publishable
              key.
            </div>
          )}

          <form className="form" onSubmit={handleSubmit}>
            {isSignUp && (
              <>
                <div className="form__row">
                  <label className="form__label" htmlFor="displayName">
                    What should we call you?
                  </label>
                  <input
                    id="displayName"
                    className="field"
                    style={{ paddingLeft: 14 }}
                    type="text"
                    required
                    maxLength={40}
                    value={displayName}
                    onChange={(e) => setDisplayName(e.target.value)}
                    placeholder="Your name"
                  />
                </div>

                <div className="form__row">
                  <label className="form__label" htmlFor="ageBand">
                    Your age
                  </label>
                  <select
                    id="ageBand"
                    className="field"
                    style={{ paddingLeft: 14 }}
                    value={ageBand}
                    onChange={(e) => setAgeBand(e.target.value)}
                  >
                    {AGE_BANDS.map((band) => (
                      <option key={band.value} value={band.value}>
                        {band.label}
                      </option>
                    ))}
                  </select>
                  <span className="form__note" style={{ textAlign: 'left' }}>
                    Stored as a band, never a birth date. It tells us which era of music
                    to lean toward.
                  </span>
                </div>

                <div className="form__row">
                  <span className="form__label">What’s the mood?</span>
                  <div className="chips">
                    {MOODS.map((mood) => (
                      <button
                        key={mood.value}
                        type="button"
                        className={`chip${moods.includes(mood.value) ? ' chip--active' : ''}`}
                        aria-pressed={moods.includes(mood.value)}
                        onClick={() => toggleMood(mood.value)}
                      >
                        {mood.label}
                      </button>
                    ))}
                  </div>
                  <span className="form__note" style={{ textAlign: 'left' }}>
                    Optional. It seeds your starting profile, and you can change it with
                    every like.
                  </span>
                </div>
              </>
            )}

            <div className="form__row">
              <label className="form__label" htmlFor="email">
                Email
              </label>
              <input
                id="email"
                className="field"
                style={{ paddingLeft: 14 }}
                type="email"
                autoComplete="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@example.com"
              />
            </div>

            <div className="form__row">
              <label className="form__label" htmlFor="password">
                Password
              </label>
              <input
                id="password"
                className="field"
                style={{ paddingLeft: 14 }}
                type="password"
                autoComplete={isSignUp ? 'new-password' : 'current-password'}
                required
                minLength={6}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="At least 6 characters"
              />
            </div>

            {error && <p className="form__error">{error}</p>}
            {notice && <p className="form__note">{notice}</p>}

            <button
              className="btn btn--primary"
              type="submit"
              disabled={busy || !isSupabaseConfigured}
            >
              {busy ? 'One moment…' : isSignUp ? 'Create account' : 'Sign in'}
            </button>
          </form>

          <p className="auth__switch">
            {isSignUp ? 'Already have an account?' : 'New to the crate?'}{' '}
            <button
              className="btn btn--ghost"
              type="button"
              onClick={() => {
                setMode(isSignUp ? 'signin' : 'signup');
                setError('');
              }}
            >
              {isSignUp ? 'Sign in instead' : 'Create one'}
            </button>
          </p>
        </div>
      </main>
    </div>
  );
}
