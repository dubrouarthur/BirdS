-- Smoke test of 0024_studio_use_cases.sql on a throwaway Postgres (never production): every operation of
-- public.bird_studio_cases, the bytea round trip, the version check, the 30-case cap, the 50 kept runs, the owners
-- kept apart, the account cascade and the client roles locked out. Each check raises an exception when it fails.
--
--   initdb + pg_ctl start (a scratch cluster), then:
--   psql -v ON_ERROR_STOP=1 -c "create role anon nologin; create role authenticated nologin;
--        create role service_role nologin; create schema auth; create table auth.users (id uuid primary key);"
--   psql -v ON_ERROR_STOP=1 -f deploy/supabase/migrations/0024_studio_use_cases.sql   (twice: it is idempotent)
--   psql -v ON_ERROR_STOP=1 -f deploy/supabase/smoke/0024_studio_use_cases_smoke.sql
\set ON_ERROR_STOP 1
begin;
insert into auth.users values ('11111111-1111-4111-8111-111111111111'), ('22222222-2222-4222-8222-222222222222');
grant usage on schema studio to service_role;
-- the direct checks below read the tables as the server's role (on Supabase, service_role holds these rights and
-- bypasses row level security)
alter role service_role bypassrls;
grant select on studio.use_cases, studio.eval_runs to service_role;
set local role service_role;
do $$
declare
  a constant uuid := '11111111-1111-4111-8111-111111111111';
  b constant uuid := '22222222-2222-4222-8222-222222222222';
  r jsonb;
  i int;
  failed boolean;
begin
  r := public.bird_studio_cases('put', a, jsonb_build_object('id', 'uc-0123abcd', 'key_id', 'k1',
         'body', encode('\x00ff11'::bytea, 'base64')));
  assert (r->>'ok')::boolean and (r->>'version')::int = 1, 'put: ' || r::text;
  r := public.bird_studio_cases('put', a, jsonb_build_object('id', 'uc-0123abcd', 'key_id', 'k1',
         'body', encode('\x0102'::bytea, 'base64'), 'expected_version', 1));
  assert (r->>'version')::int = 2, 'put v2: ' || r::text;
  failed := false;
  begin
    perform public.bird_studio_cases('put', a, jsonb_build_object('id', 'uc-0123abcd', 'key_id', 'k1',
            'body', 'AA==', 'expected_version', 1));
  exception when others then
    failed := sqlerrm = 'version_conflict';
  end;
  assert failed, 'a stale version is refused';
  r := public.bird_studio_cases('get', a, jsonb_build_object('id', 'uc-0123abcd'));
  assert decode(r->>'body', 'base64') = '\x0102'::bytea and (r->>'version')::int = 2, 'get: ' || r::text;
  failed := false;
  begin
    perform public.bird_studio_cases('get', b, jsonb_build_object('id', 'uc-0123abcd'));
  exception when others then
    failed := sqlerrm = 'not_found';
  end;
  assert failed, 'another owner cannot read it';
  r := public.bird_studio_cases('list', a, '{}'::jsonb);
  assert jsonb_array_length(r->'items') = 1, 'list: ' || r::text;
  -- runs: figures in clear, grades sealed, the 50 latest kept
  for i in 1..52 loop
    perform public.bird_studio_cases('run_put', a, jsonb_build_object('case_id', 'uc-0123abcd',
            'run_id', 'r-' || lpad(i::text, 8, '0'), 'agent_id', 'agent-0001', 'agent_version', i,
            'metrics', jsonb_build_object('pass_rate', 80), 'key_id', 'k1', 'grades', 'AA=='));
  end loop;
  r := public.bird_studio_cases('runs_list', a, jsonb_build_object('case_id', 'uc-0123abcd'));
  assert jsonb_array_length(r->'items') = 50, 'runs kept: ' || jsonb_array_length(r->'items');
  failed := false;
  begin
    perform public.bird_studio_cases('run_put', b, jsonb_build_object('case_id', 'uc-0123abcd', 'run_id', 'r-00000099',
            'key_id', 'k1', 'grades', 'AA=='));
  exception when others then
    failed := sqlerrm = 'not_found';
  end;
  assert failed, 'a run needs the owner''s case';
  -- the cap of 30
  for i in 2..30 loop
    perform public.bird_studio_cases('put', a, jsonb_build_object('id', 'uc-' || lpad(i::text, 8, '0'), 'key_id', 'k1',
            'body', 'AA=='));
  end loop;
  failed := false;
  begin
    perform public.bird_studio_cases('put', a, jsonb_build_object('id', 'uc-zzzzzzzz', 'key_id', 'k1', 'body', 'AA=='));
  exception when others then
    failed := sqlerrm = 'limit_cases';
  end;
  assert failed, 'the 31st case is refused';
  -- delete cascades to the runs
  perform public.bird_studio_cases('delete', a, jsonb_build_object('id', 'uc-0123abcd'));
  assert not exists (select 1 from studio.eval_runs where case_id = 'uc-0123abcd'), 'runs go with their case';
  perform public.bird_studio_cases('wipe', a, '{}'::jsonb);
  assert not exists (select 1 from studio.use_cases where owner = a), 'wipe';
end $$;
reset role;
-- the client roles see nothing and cannot call the function
do $$
begin
  assert not has_table_privilege('anon', 'studio.use_cases', 'select'), 'anon cannot read';
  assert not has_table_privilege('authenticated', 'studio.eval_runs', 'select'), 'authenticated cannot read';
  assert not has_function_privilege('anon', 'public.bird_studio_cases(text, uuid, jsonb)', 'execute'), 'anon cannot call';
  assert not has_function_privilege('authenticated', 'public.bird_studio_cases(text, uuid, jsonb)', 'execute'),
    'authenticated cannot call';
end $$;
-- the account cascade
insert into studio.use_cases (owner, id, key_id, body_sealed) values ('22222222-2222-4222-8222-222222222222',
  'uc-cascade1', 'k1', '\x00');
delete from auth.users where id = '22222222-2222-4222-8222-222222222222';
do $$ begin assert not exists (select 1 from studio.use_cases where id = 'uc-cascade1'), 'cascade'; end $$;
rollback;
\echo 0024 smoke: ok
