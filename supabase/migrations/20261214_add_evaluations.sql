-- Vinyl Crate — the listener study behind Precision@10.
--
-- A participant is shown twenty tracks, shuffled: the ten the recommender
-- picked for them and ten drawn at random from the same catalogue. They mark
-- the ones they like without knowing which list a track came from. Each
-- submission is one row here, and Precision@10 for a list is hits / k.

create table if not exists public.evaluations (
  id bigint generated always as identity primary key,
  user_id uuid not null default auth.uid() references auth.users (id) on delete cascade,
  k integer not null default 10 check (k > 0),
  personalized_ids text[] not null,
  random_ids text[] not null,
  liked_ids text[] not null default '{}',
  personalized_hits integer not null check (personalized_hits >= 0),
  random_hits integer not null check (random_hits >= 0),
  created_at timestamptz not null default now(),
  check (personalized_hits <= k and random_hits <= k)
);

comment on table public.evaluations is
  'Blind listener study: hits in the personalised and the random Top 10.';

create index if not exists evaluations_user_idx on public.evaluations (user_id);

alter table public.evaluations enable row level security;

drop policy if exists "Users read own evaluations" on public.evaluations;
create policy "Users read own evaluations"
  on public.evaluations for select
  using (auth.uid() = user_id);

drop policy if exists "Users insert own evaluations" on public.evaluations;
create policy "Users insert own evaluations"
  on public.evaluations for insert
  with check (auth.uid() = user_id);

-- A participant may withdraw their own answers from the study.
drop policy if exists "Users delete own evaluations" on public.evaluations;
create policy "Users delete own evaluations"
  on public.evaluations for delete
  using (auth.uid() = user_id);

grant select, insert, delete on table public.evaluations to authenticated;

-- The study result across every participant. Listeners cannot read each
-- other's rows, so this runs as the owner and returns only aggregates:
-- no ids, no tracks, nothing that identifies anyone.
create or replace function public.evaluation_summary()
returns table (
  participants bigint,
  evaluations bigint,
  mean_personalized double precision,
  mean_random double precision
)
language sql
stable
security definer
set search_path = public, pg_temp
as $$
  select
    count(distinct user_id),
    count(*),
    coalesce(avg(personalized_hits::double precision / k), 0),
    coalesce(avg(random_hits::double precision / k), 0)
  from public.evaluations;
$$;

revoke all on function public.evaluation_summary() from public;
grant execute on function public.evaluation_summary() to authenticated;
