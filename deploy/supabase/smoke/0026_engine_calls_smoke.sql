-- Smoke test of 0026_engine_calls.sql on a throwaway Postgres (never production): every operation of
-- public.bird_engine_calls, the bytea round trip, the compare-and-swap, insert-only call records (a pending one
-- replaced once), the per-turn file budget, the lease, the one-minute window, revocation, wipe_owner, the 24-hour
-- purge with its cascade, and the client roles locked out. Each check raises an exception when it fails.
--
--   initdb + pg_ctl start (a scratch cluster), then:
--   psql -v ON_ERROR_STOP=1 -c "create role anon nologin; create role authenticated nologin;
--        create role service_role nologin;"
--   psql -v ON_ERROR_STOP=1 -f deploy/supabase/migrations/0026_engine_calls.sql   (twice: it is idempotent)
--   psql -v ON_ERROR_STOP=1 -f deploy/supabase/smoke/0026_engine_calls_smoke.sql
\set ON_ERROR_STOP 1
begin;
grant usage on schema engine to service_role;
alter role service_role bypassrls;
grant select, update on engine.sessions, engine.calls, engine.files, engine.leases, engine.hits to service_role;
set local role service_role;
do $$
declare
  t1 constant text := 'abcdefghijklmnopqrstuvwxyz';
  t2 constant text := 'zyxwvutsrqponmlkjihgfedcba';
  o1 constant text := 'u-0123456789abcdef0123456789abcdef';
  o2 constant text := 'u-fedcba9876543210fedcba9876543210';
  body constant text := encode('sealed-bytes'::bytea, 'base64');
  exp bigint := extract(epoch from now() + interval '1 hour')::bigint;
  r jsonb;
  failed boolean;
  i int;
begin
  -- sessions
  r := public.bird_engine_calls('session_put', jsonb_build_object('tid', t1, 'owner', o1, 'key_id', 'k1', 'body', body, 'exp', exp));
  if (r->>'version')::int <> 1 then raise exception 'session_put'; end if;
  failed := false;
  begin
    perform public.bird_engine_calls('session_put', jsonb_build_object('tid', t1, 'owner', o1, 'key_id', 'k1', 'body', body, 'exp', exp));
  exception when others then failed := sqlerrm = 'exists'; end;
  if not failed then raise exception 'a turn id is written once'; end if;
  r := public.bird_engine_calls('session_get', jsonb_build_object('tid', t1));
  if decode(r->>'body', 'base64') <> 'sealed-bytes'::bytea or r->>'owner' <> o1 or (r->>'exp')::bigint <> exp
     or (r->>'revoked')::boolean then
    raise exception 'session_get %', r;
  end if;
  r := public.bird_engine_calls('session_cas', jsonb_build_object('tid', t1, 'version', 1, 'key_id', 'k1', 'body', body));
  if (r->>'version')::int <> 2 then raise exception 'session_cas'; end if;
  failed := false;
  begin
    perform public.bird_engine_calls('session_cas', jsonb_build_object('tid', t1, 'version', 1, 'key_id', 'k1', 'body', body));
  exception when others then failed := sqlerrm = 'version_conflict'; end;
  if not failed then raise exception 'a stale version is refused'; end if;
  failed := false;
  begin
    perform public.bird_engine_calls('session_get', jsonb_build_object('tid', t2));
  exception when others then failed := sqlerrm = 'not_found'; end;
  if not failed then raise exception 'unknown turn'; end if;
  failed := false;
  begin
    perform public.bird_engine_calls('session_get', jsonb_build_object('tid', 'not a turn'));
  exception when others then failed := sqlerrm = 'bad_request'; end;
  if not failed then raise exception 'a malformed turn id'; end if;

  -- call records: insert-only, a pending one replaced once
  perform public.bird_engine_calls('call_put', jsonb_build_object('tid', t1, 'call_id', 'call_1', 'key_id', 'k1', 'body', body, 'status', 'done'));
  failed := false;
  begin
    perform public.bird_engine_calls('call_put', jsonb_build_object('tid', t1, 'call_id', 'call_1', 'key_id', 'k1', 'body', body, 'status', 'error', 'replace', true));
  exception when others then failed := sqlerrm = 'exists'; end;
  if not failed then raise exception 'a done record is never replaced'; end if;
  perform public.bird_engine_calls('call_put', jsonb_build_object('tid', t1, 'call_id', 'call_2', 'key_id', 'k1', 'body', body, 'status', 'pending'));
  perform public.bird_engine_calls('call_put', jsonb_build_object('tid', t1, 'call_id', 'call_2', 'key_id', 'k1', 'body', body, 'status', 'denied', 'replace', true));
  r := public.bird_engine_calls('call_get', jsonb_build_object('tid', t1, 'call_id', 'call_2'));
  if r->>'status' <> 'denied' or r->>'owner' <> o1 or decode(r->>'body', 'base64') <> 'sealed-bytes'::bytea then
    raise exception 'call_get %', r;
  end if;
  r := public.bird_engine_calls('call_list', jsonb_build_object('tid', t1));
  if jsonb_array_length(r->'items') <> 2 then raise exception 'call_list %', r; end if;

  -- files: the per-turn budget
  r := public.bird_engine_calls('file_put', jsonb_build_object('tid', t1, 'fkey', '0123456789abcdef', 'key_id', 'k1', 'body', body, 'size', 600, 'limit', 1000));
  if (r->>'total')::int <> 600 then raise exception 'file_put %', r; end if;
  failed := false;
  begin
    perform public.bird_engine_calls('file_put', jsonb_build_object('tid', t1, 'fkey', 'fedcba9876543210', 'key_id', 'k1', 'body', body, 'size', 600, 'limit', 1000));
  exception when others then failed := sqlerrm = 'limit_bytes'; end;
  if not failed then raise exception 'the turn file budget'; end if;
  r := public.bird_engine_calls('file_put', jsonb_build_object('tid', t1, 'fkey', '0123456789abcdef', 'key_id', 'k1', 'body', body, 'size', 900, 'limit', 1000));
  if (r->>'total')::int <> 900 then raise exception 'the same file written again replaces itself %', r; end if;
  r := public.bird_engine_calls('file_get', jsonb_build_object('tid', t1, 'fkey', '0123456789abcdef'));
  if (r->>'size')::int <> 900 or decode(r->>'body', 'base64') <> 'sealed-bytes'::bytea then raise exception 'file_get'; end if;

  -- lease
  perform public.bird_engine_calls('lock', jsonb_build_object('tid', t1, 'holder', 'call_3', 'ttl', 60));
  perform public.bird_engine_calls('lock', jsonb_build_object('tid', t1, 'holder', 'call_3', 'ttl', 60));
  failed := false;
  begin
    perform public.bird_engine_calls('lock', jsonb_build_object('tid', t1, 'holder', 'call_4', 'ttl', 60));
  exception when others then failed := sqlerrm = 'busy'; end;
  if not failed then raise exception 'one acting tool at a time'; end if;
  perform public.bird_engine_calls('unlock', jsonb_build_object('tid', t1, 'holder', 'call_3'));
  perform public.bird_engine_calls('lock', jsonb_build_object('tid', t1, 'holder', 'call_4', 'ttl', 60));
  update engine.leases set until = clock_timestamp() - interval '1 second' where tid = t1;
  perform public.bird_engine_calls('lock', jsonb_build_object('tid', t1, 'holder', 'call_5', 'ttl', 60));

  -- one-minute window
  for i in 1..3 loop
    perform public.bird_engine_calls('hit', jsonb_build_object('tid', t1, 'limit', 3));
  end loop;
  failed := false;
  begin
    perform public.bird_engine_calls('hit', jsonb_build_object('tid', t1, 'limit', 3));
  exception when others then failed := sqlerrm = 'rate_limited'; end;
  if not failed then raise exception 'the per-minute limit'; end if;

  -- revocation
  perform public.bird_engine_calls('revoke', jsonb_build_object('tid', t1));
  r := public.bird_engine_calls('session_get', jsonb_build_object('tid', t1));
  if not (r->>'revoked')::boolean then raise exception 'revoke'; end if;
  if exists (select 1 from engine.leases where tid = t1) then raise exception 'a revoked turn holds no lease'; end if;

  -- wipe_owner: another owner's turn stays
  perform public.bird_engine_calls('session_put', jsonb_build_object('tid', t2, 'owner', o2, 'key_id', 'k1', 'body', body, 'exp', exp));
  perform public.bird_engine_calls('wipe_owner', jsonb_build_object('owner', o1));
  if exists (select 1 from engine.sessions where tid = t1) or exists (select 1 from engine.calls where tid = t1)
     or exists (select 1 from engine.files where tid = t1) or exists (select 1 from engine.hits where tid = t1) then
    raise exception 'wipe_owner leaves nothing of the owner';
  end if;
  if not exists (select 1 from engine.sessions where tid = t2) then raise exception 'wipe_owner touched another owner'; end if;

  -- purge after 24 hours, with its cascade
  perform public.bird_engine_calls('call_put', jsonb_build_object('tid', t2, 'call_id', 'c', 'key_id', 'k1', 'body', body));
  update engine.sessions set created_at = now() - interval '25 hours' where tid = t2;
  r := public.bird_engine_calls('purge', '{}'::jsonb);
  if (r->>'removed')::int <> 1 or exists (select 1 from engine.calls where tid = t2) then raise exception 'purge %', r; end if;
end $$;
reset role;

-- the client roles cannot reach the tables nor the function
do $$
begin
  if has_function_privilege('anon', 'public.bird_engine_calls(text, jsonb)', 'execute')
     or has_function_privilege('authenticated', 'public.bird_engine_calls(text, jsonb)', 'execute') then
    raise exception 'client roles must not execute bird_engine_calls';
  end if;
  if has_table_privilege('anon', 'engine.sessions', 'select') or has_table_privilege('authenticated', 'engine.calls', 'select') then
    raise exception 'client roles must not read the engine tables';
  end if;
  if not (select relrowsecurity from pg_class where oid = 'engine.calls'::regclass) then
    raise exception 'row level security';
  end if;
end $$;
rollback;
\echo 0026_engine_calls smoke: OK
