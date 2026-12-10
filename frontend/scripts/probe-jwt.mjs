// Does this Supabase project publish a JWKS endpoint (asymmetric signing),
// or does it use a shared HS256 secret?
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

console.log('--- JWKS endpoint ---');
try {
  const response = await fetch(`${url}/auth/v1/.well-known/jwks.json`, {
    headers: { apikey: env.VITE_SUPABASE_PUBLISHABLE_KEY },
  });
  console.log('  status:', response.status);
  const body = await response.text();
  console.log('  body:', body.slice(0, 400));
} catch (error) {
  console.log('  error:', error.message);
}

console.log('\n--- token header/payload (from a real sign-in) ---');
const supabase = createClient(url, env.VITE_SUPABASE_PUBLISHABLE_KEY);
const { data, error } = await supabase.auth.signInWithPassword({
  email: env.TESTING_USER_EMAIL,
  password: env.TESTING_USER_PASSWORD,
});
if (error) {
  console.log('  sign-in failed:', error.message);
  process.exit(1);
}

const token = data.session.access_token;
const payload = JSON.parse(Buffer.from(token.split('.')[1], 'base64url').toString());
const header = JSON.parse(Buffer.from(token.split('.')[0], 'base64url').toString());
console.log('  header:', header);
console.log('  payload keys:', Object.keys(payload));
console.log('  sub:', payload.sub, 'role:', payload.role, 'iss:', payload.iss);
console.log('  aud:', payload.aud, 'exp:', payload.exp);

console.log('\n--- can a third party validate the token with the publishable key? ---');
const check = await fetch(`${url}/auth/v1/user`, {
  headers: {
    apikey: env.VITE_SUPABASE_PUBLISHABLE_KEY,
    Authorization: `Bearer ${token}`,
  },
});
console.log('  GET /auth/v1/user ->', check.status);
