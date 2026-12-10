-- Vinyl Crate — Supabase schema
-- Run this once in the Supabase SQL editor.
-- Data source: Kaggle "Spotify 1.2M+ Songs" by Rodolfo Figueroa (dataset/tracks_features.csv)

-- ---------------------------------------------------------------------------
-- Profiles: what we learned about the listener
-- ---------------------------------------------------------------------------

create table if not exists public.profiles (
  id uuid primary key references auth.users (id) on delete cascade,
  display_name text,
  age_band text check (age_band in ('under_18', '18_24', '25_34', '35_44', '45_plus')),
  moods text[] not null default '{}',
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

comment on table public.profiles is
  'Signup details: display name, age band and mood preferences. Never a birth date.';

alter table public.profiles enable row level security;

drop policy if exists "Users read own profile" on public.profiles;
create policy "Users read own profile"
  on public.profiles for select
  using (auth.uid() = id);

drop policy if exists "Users insert own profile" on public.profiles;
create policy "Users insert own profile"
  on public.profiles for insert
  with check (auth.uid() = id);

drop policy if exists "Users update own profile" on public.profiles;
create policy "Users update own profile"
  on public.profiles for update
  using (auth.uid() = id);

-- ---------------------------------------------------------------------------
-- Taste: the listener's evolving audio-feature profile
-- ---------------------------------------------------------------------------

create table if not exists public.taste_profiles (
  user_id uuid primary key references auth.users (id) on delete cascade,
  -- Six dimensions, 0..1: danceability, energy, acousticness,
  -- instrumentalness, valence, min(tempo, 250) / 250
  vector double precision[] not null default '{0,0,0,0,0,0}',
  -- The shape before any feedback, so the shift stays visible
  base_vector double precision[] not null default '{0,0,0,0,0,0}',
  updated_at timestamptz not null default now()
);

alter table public.taste_profiles enable row level security;

drop policy if exists "Users read own taste profile" on public.taste_profiles;
create policy "Users read own taste profile"
  on public.taste_profiles for select
  using (auth.uid() = user_id);

drop policy if exists "Users write own taste profile" on public.taste_profiles;
create policy "Users write own taste profile"
  on public.taste_profiles for insert
  with check (auth.uid() = user_id);

drop policy if exists "Users update own taste profile" on public.taste_profiles;
create policy "Users update own taste profile"
  on public.taste_profiles for update
  using (auth.uid() = user_id);

-- ---------------------------------------------------------------------------
-- Sessions: the artists a listener picked
-- ---------------------------------------------------------------------------

create table if not exists public.sessions (
  user_id uuid primary key references auth.users (id) on delete cascade,
  selected_artists text[] not null default '{}',
  -- Artists the listener opted out of. They stay in selected_artists as a
  -- record of the original choice, but they no longer shape - or appear
  -- in - the recommendations.
  excluded_artists text[] not null default '{}',
  deep_cuts boolean not null default false,
  updated_at timestamptz not null default now()
);

-- The table above already exists on databases that were created before
-- excluded_artists was added, so add the column separately.
alter table public.sessions
  add column if not exists excluded_artists text[] not null default '{}';

alter table public.sessions enable row level security;

drop policy if exists "Users read own session" on public.sessions;
create policy "Users read own session"
  on public.sessions for select
  using (auth.uid() = user_id);

drop policy if exists "Users write own session" on public.sessions;
create policy "Users write own session"
  on public.sessions for insert
  with check (auth.uid() = user_id);

drop policy if exists "Users update own session" on public.sessions;
create policy "Users update own session"
  on public.sessions for update
  using (auth.uid() = user_id);

-- ---------------------------------------------------------------------------
-- Feedback: every like and dislike
-- ---------------------------------------------------------------------------

create table if not exists public.feedback (
  id bigint generated always as identity primary key,
  user_id uuid not null references auth.users (id) on delete cascade,
  track_id text not null,
  track_name text,
  artist text,
  action text not null check (action in ('like', 'dislike')),
  created_at timestamptz not null default now(),
  unique (user_id, track_id)
);

create index if not exists feedback_user_idx on public.feedback (user_id);

alter table public.feedback enable row level security;

drop policy if exists "Users read own feedback" on public.feedback;
create policy "Users read own feedback"
  on public.feedback for select
  using (auth.uid() = user_id);

drop policy if exists "Users insert own feedback" on public.feedback;
create policy "Users insert own feedback"
  on public.feedback for insert
  with check (auth.uid() = user_id);

drop policy if exists "Users delete own feedback" on public.feedback;
create policy "Users delete own feedback"
  on public.feedback for delete
  using (auth.uid() = user_id);

-- ---------------------------------------------------------------------------
-- Artists: public search catalog
-- ---------------------------------------------------------------------------

create table if not exists public.artists (
  name text primary key,
  track_count integer not null default 0,
  image_url text,
  -- Mean of the artist's track vectors, six dimensions, 0..1
  profile double precision[] not null default '{0,0,0,0,0,0}'
);

create index if not exists artists_count_idx on public.artists (track_count desc);

alter table public.artists enable row level security;

-- The catalogue is public reference data: everyone may read it.
drop policy if exists "Anyone reads artists" on public.artists;
create policy "Anyone reads artists"
  on public.artists for select
  using (true);

-- ---------------------------------------------------------------------------
-- Grants
--
-- Row-level security decides *which rows* a listener may touch, but the
-- database still has to grant the *privileges* first. This project's
-- default privileges for the `postgres` role only give `authenticated`
-- TRUNCATE/REFERENCES/TRIGGER, so every read and write would fail with
-- "permission denied for table" even with the policies below in place.
-- These grants are explicit and idempotent.
-- ---------------------------------------------------------------------------

grant usage on schema public to anon, authenticated, service_role;

grant select, insert, update, delete on table public.profiles to authenticated;
grant select, insert, update, delete on table public.taste_profiles to authenticated;
grant select, insert, update, delete on table public.sessions to authenticated;
grant select, insert, update, delete on table public.feedback to authenticated;

-- The artist catalogue is public reference data: readable by everyone,
-- including anonymous visitors.
grant select on table public.artists to anon, authenticated;

-- ---------------------------------------------------------------------------
-- Keep updated_at honest
-- ---------------------------------------------------------------------------

create or replace function public.touch_updated_at()
returns trigger
language plpgsql
as $$
begin
  new.updated_at = now();
  return new;
end;
$$;

drop trigger if exists profiles_touch on public.profiles;
create trigger profiles_touch
  before update on public.profiles
  for each row execute function public.touch_updated_at();

drop trigger if exists taste_touch on public.taste_profiles;
create trigger taste_touch
  before update on public.taste_profiles
  for each row execute function public.touch_updated_at();

drop trigger if exists sessions_touch on public.sessions;
create trigger sessions_touch
  before update on public.sessions
  for each row execute function public.touch_updated_at();
