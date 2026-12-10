create or replace function public.set_listener_feedback(
  p_track_id text,
  p_track_name text,
  p_artist text,
  p_action text
)
returns void
language plpgsql
security invoker
set search_path = public, pg_temp
as $$
declare
  listener_id uuid := auth.uid();
begin
  if listener_id is null then
    raise exception 'Sign in is required to save feedback.';
  end if;

  if p_action is not null and p_action not in ('like', 'dislike') then
    raise exception 'Feedback action must be like, dislike, or null.';
  end if;

  delete from public.feedback
  where user_id = listener_id and track_id = p_track_id;

  if p_action is not null then
    insert into public.feedback (user_id, track_id, track_name, artist, action)
    values (listener_id, p_track_id, p_track_name, p_artist, p_action);
  end if;
end;
$$;

revoke all on function public.set_listener_feedback(text, text, text, text) from public;
grant execute on function public.set_listener_feedback(text, text, text, text) to authenticated;
