// Remove the rows written by check-rls.mjs so the test account is left tidy.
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

const supabase = createClient(env.VITE_SUPABASE_URL, env.VITE_SUPABASE_PUBLISHABLE_KEY);

const { data, error } = await supabase.auth.signInWithPassword({
  email: env.TESTING_USER_EMAIL,
  password: env.TESTING_USER_PASSWORD,
});
if (error) {
  console.log('sign-in failed:', error.message);
  process.exit(1);
}

const userId = data.user.id;

for (const table of ['feedback', 'sessions', 'taste_profiles']) {
  const { error: deleteError } = await supabase.from(table).delete().eq('user_id', userId);
  console.log(`  ${table}: ${deleteError ? deleteError.message : 'cleared'}`);
}

const { error: profileError } = await supabase.from('profiles').delete().eq('id', userId);
console.log(`  profiles: ${profileError ? profileError.message : 'cleared'}`);
