-- Chat documents sent by parts (birds/web/chat_upload.py) are kept sealed in engine.sessions / engine.calls under
-- an owner key of their own, prefixed `up-`. Their reference stops working 30 minutes after the first part, but
-- migration 0026 only removed the rows 24 hours after they were created: a 20 MB document attached at 9:00 was
-- still stored the next morning. From now on these rows go two minutes after their expiry (the delay lets a
-- read that started in time finish). Nothing else changes: the turns of the engine keep their 24 hours, and the
-- 24-hour purge of 0026 remains the backstop for every row.
--
-- The cleanup rides on each new session, like the purge of 0026 (`session_put`), through a statement trigger: the
-- entry point public.bird_engine_calls is not redefined. engine.calls, engine.hits and engine.leases follow by
-- `on delete cascade`. Idempotent.
create index if not exists engine_sessions_upload_exp on engine.sessions (exp) where owner like 'up-%';

create or replace function engine.drop_expired_uploads()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  delete from engine.sessions x where x.owner like 'up-%' and x.exp < now() - interval '2 minutes';
  return null;
end;
$$;

revoke all on function engine.drop_expired_uploads() from public, anon, authenticated;

drop trigger if exists engine_sessions_drop_expired_uploads on engine.sessions;
create trigger engine_sessions_drop_expired_uploads
  after insert on engine.sessions
  for each statement execute function engine.drop_expired_uploads();
