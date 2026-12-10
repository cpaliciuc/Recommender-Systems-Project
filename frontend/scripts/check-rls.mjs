// End-to-end check of the Supabase schema under a real signed-in listener.
// Reads test credentials from frontend/.env, writes every table, reads back.
//
// Usage: node scripts/check-rls.mjs
import fs from 'node:fs';
import { createClient } from '@supabase/supabase-js';

const env = Object.fromEntries(
  fs
    .readFileSync(new URL('../.env', import.meta.url), 'utf8')
    .split('\n')
    .filter((line) => line.includes('='))
    .map((line) => {
      const index = line.indexOf('=');
      return [line.slice(0, index).trim(), line.slice(index + 1).trim()];
    }),
);

function pickEnv(...patterns) {
  for (const pattern of patterns) {
    const match = Object.entries(env).find(([key]) => pattern.test(key));
    if (match) return match[1];
  }
  return undefined;
}

const url = pickEnv(/SUPABASE_URL$/);
const key = pickEnv(/SUPABASE_(PUBLISHABLE|ANON)_KEY$/);
const email = pickEnv(/^TESTING_USER_EMAIL$/, /EMAIL$/);
const password = pickEnv(/^TESTING_USER_PASSWORD$/, /PASSWORD$/);

if (!url || !key || !email || !password) {
  console.log('Need VITE_SUPABASE_URL, a publishable key, and an EMAIL/PASSWORD pair in frontend/.env');
  process.exit(1);
}

const supabase = createClient(url, key);

const { data, error } = await supabase.auth.signInWithPassword({ email, password });
if (error) {
  console.log('sign-in failed:', error.message);
  process.exit(1);
}

const userId = data.user.id;
console.log('signed in:', email, '->', userId);

const checks = [
  [
    'profiles',
    { id: userId, display_name: 'RLS Check', age_band: '25_34', moods: ['calm'] },
    'id',
  ],
  [
    'sessions',
    { user_id: userId, selected_artists: ['Radiohead'], deep_cuts: true },
    'user_id',
  ],
  [
    'taste_profiles',
    {
      user_id: userId,
      vector: [0.1, 0.2, 0.3, 0.4, 0.5, 0.6],
      base_vector: [0.6, 0.5, 0.4, 0.3, 0.2, 0.1],
    },
    'user_id',
  ],
  [
    'feedback',
    {
      user_id: userId,
      track_id: 'rls-check-track',
      track_name: 'RLS Check Track',
      artist: 'RLS Check Artist',
      action: 'like',
    },
    'user_id,track_id',
  ],
];

let failures = 0;

for (const [table, row, onConflict] of checks) {
  const { error: writeError } = await supabase.from(table).upsert(row, { onConflict });
  if (writeError) {
    console.log(`  WRITE FAIL ${table}: ${writeError.message}`);
    failures += 1;
    continue;
  }
  const { data: readBack, error: readError } = await supabase
    .from(table)
    .select('*')
    .limit(1);
  if (readError) {
    console.log(`  READ FAIL  ${table}: ${readError.message}`);
    failures += 1;
  } else {
    console.log(`  OK    ${table} (wrote + read ${readBack?.length ?? 0} row)`);
  }
}

// The feedback table should expose the set_listener_feedback RPC used by the app.
const { error: rpcError } = await supabase.rpc('set_listener_feedback', {
  p_track_id: 'rls-check-track',
  p_track_name: 'RLS Check Track',
  p_artist: 'RLS Check Artist',
  p_action: 'like',
});
console.log(
  rpcError ? `  RPC FAIL  set_listener_feedback: ${rpcError.message}` : '  OK    set_listener_feedback RPC',
);
if (rpcError) failures += 1;

// Clean up the probe row so the test account is left tidy.
await supabase.from('feedback').delete().eq('track_id', 'rls-check-track');

console.log(failures === 0 ? '\nAll Supabase checks passed.' : `\n${failures} check(s) failed.`);
process.exit(failures === 0 ? 0 : 1);
