// Diagnostic: which listener tables exist in the Supabase project?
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

const url = env.VITE_SUPABASE_URL;
const key = env.VITE_SUPABASE_PUBLISHABLE_KEY || env.VITE_SUPABASE_ANON_KEY;

if (!url || !key) {
  console.log('Missing VITE_SUPABASE_URL or key in frontend/.env');
  process.exit(1);
}

console.log('project:', url);
const supabase = createClient(url, key);

const tables = ['profiles', 'sessions', 'taste_profiles', 'feedback', 'artists'];

for (const table of tables) {
  const { error } = await supabase.from(table).select('*').limit(1);
  if (!error) {
    console.log(`  OK    ${table}`);
  } else if (/Could not find the table|does not exist|schema cache/i.test(error.message)) {
    console.log(`  MISS  ${table}  -> ${error.message}`);
  } else {
    console.log(`  ERROR ${table}  -> ${error.message}`);
  }
}
