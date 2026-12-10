-- Vinyl Crate — let a listener opt out of individual artists.
--
-- The artists a listener picked at onboarding stay in selected_artists as a
-- record of that choice. excluded_artists lists the ones they later opted
-- out of: they no longer shape the recommendations and their tracks are not
-- suggested any more.

alter table public.sessions
  add column if not exists excluded_artists text[] not null default '{}';

comment on column public.sessions.excluded_artists is
  'Artists the listener opted out of; they no longer shape the recommendations.';
