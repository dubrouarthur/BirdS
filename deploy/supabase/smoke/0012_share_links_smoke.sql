-- Smoke test of 0012_share_links.sql on a throwaway Postgres (never production): every operation of
-- public.bird_share, the bytea round trip, expiry, the per-hour cap, the owner checks, the account cascade and the
-- client roles locked out. Each check raises an exception when it fails.
--
--   initdb + pg_ctl start (a scratch cluster), then:
--   psql -v ON_ERROR_STOP=1 -c "create role anon nologin; create role authenticated nologin;
--        create role service_role nologin; create schema auth; create table auth.users (id uuid primary key);"
--   psql -v ON_ERROR_STOP=1 -f deploy/supabase/migrations/0012_share_links.sql   (twice: it is idempotent)
--   psql -v ON_ERROR_STOP=1 -f deploy/supabase/smoke/0012_share_links_smoke.sql
\set ON_ERROR_STOP 1
begin;
insert into auth.users values ('11111111-1111-4111-8111-111111111111'), ('22222222-2222-4222-8222-222222222222');
set local role service_role;
do $$
declare
  a constant uuid := '11111111-1111-4111-8111-111111111111';
  b constant uuid := '22222222-2222-4222-8222-222222222222';
  r jsonb;
  i int;
begin
  r := public.bird_share('create', a, jsonb_build_object('id', 'AAAAAAAAAAAAAAAAAAAAAA', 'conv_id', 'c1', 'expires', null,
         'n', 2, 'key_id', 'k1', 'meta', encode('meta'::bytea, 'base64'), 'body', encode('\x00ff11'::bytea, 'base64'),
         'max_day', 30, 'max_live', 200, 'max_hour', 10));
  assert (r->>'ok')::boolean and r->>'expires' is null, 'create: ' || r::text;
  r := public.bird_share('create', a, jsonb_build_object('id', 'BBBBBBBBBBBBBBBBBBBBBB', 'conv_id', 'c2',
         'expires', (now() + interval '1 day')::text, 'n', 2, 'key_id', 'k1', 'meta', 'bQ==', 'body', 'Yg=='));
  assert (r->>'ok')::boolean and r->>'expires' is not null, 'create with expiry: ' || r::text;
  r := public.bird_share('create', a, jsonb_build_object('id', 'CCCCCCCCCCCCCCCCCCCCCC', 'conv_id', 'c3',
         'expires', (now() - interval '1 second')::text, 'n', 2, 'key_id', 'k1', 'meta', 'bQ==', 'body', 'Yg=='));
  -- the bytea crosses as base64 and comes back the same
  r := public.bird_share('get', null, '{"id": "AAAAAAAAAAAAAAAAAAAAAA"}');
  assert r->>'body' = encode('\x00ff11'::bytea, 'base64') and (r->>'owner')::uuid = a, 'get: ' || r::text;
  r := public.bird_share('get', null, '{"id": "AAAAAAAAAAAAAAAAAAAAAA", "count": false}');
  r := public.bird_share('get', null, '{"id": "CCCCCCCCCCCCCCCCCCCCCC"}');
  assert r->>'code' = 'expired', 'an expired link: ' || r::text;
  r := public.bird_share('get', null, '{"id": "CCCCCCCCCCCCCCCCCCCCCC"}');
  assert r->>'code' = 'not_found', 'an expired link is deleted once asked: ' || r::text;
  r := public.bird_share('list', a, '{}');
  assert jsonb_array_length(r->'items') = 2, 'list: ' || r::text;
  assert (select (x->>'views')::int from jsonb_array_elements(r->'items') x where x->>'id' = 'AAAAAAAAAAAAAAAAAAAAAA') = 1,
    'one view counted (the count:false read is not): ' || r::text;
  r := public.bird_share('revoke', b, '{"id": "AAAAAAAAAAAAAAAAAAAAAA"}');
  assert not (r->>'ok')::boolean and r->>'code' = 'not_found', 'another person cannot revoke: ' || r::text;
  r := public.bird_share('revoke_conv', a, '{"conv_ids": ["c2", "zz"]}');
  assert (r->>'revoked')::int = 1, 'revoke_conv: ' || r::text;
  r := public.bird_share('kill', null, '{"id": "AAAAAAAAAAAAAAAAAAAAAA"}');
  assert (r->>'ok')::boolean, 'kill: ' || r::text;
  r := public.bird_share('kill', null, '{"id": "AAAAAAAAAAAAAAAAAAAAAA"}');
  assert r->>'code' = 'not_found', 'kill twice: ' || r::text;
  for i in 1..11 loop
    r := public.bird_share('create', b, jsonb_build_object('id', rpad('H' || i, 22, 'x'), 'conv_id', 'c', 'n', 1,
           'key_id', 'k1', 'meta', 'bQ==', 'body', 'Yg==', 'max_hour', 10));
  end loop;
  assert r->>'code' = 'limit_hour', 'the eleventh link of the hour: ' || r::text;
  r := public.bird_share('revoke_all', b, '{}');
  assert (r->>'revoked')::int = 10, 'revoke_all: ' || r::text;
  begin
    r := public.bird_share('drop_everything', a, '{}');
    assert false, 'an unknown operation must fail';
  exception when raise_exception then null;
  end;
end $$;
reset role;
-- deleting the account takes its links and its counters
delete from auth.users where id = '22222222-2222-4222-8222-222222222222';
do $$ begin
  assert not exists (select 1 from bird.share_links where user_id = '22222222-2222-4222-8222-222222222222'), 'cascade';
  assert not exists (select 1 from bird.share_daily where user_id = '22222222-2222-4222-8222-222222222222'), 'cascade';
  assert not has_function_privilege('anon', 'public.bird_share(text, uuid, jsonb)', 'execute'), 'anon executes';
  assert not has_function_privilege('authenticated', 'public.bird_share(text, uuid, jsonb)', 'execute'), 'authenticated';
  assert not has_table_privilege('anon', 'bird.share_links', 'select'), 'anon reads the table';
  assert not has_table_privilege('authenticated', 'bird.share_links', 'select'), 'authenticated reads the table';
end $$;
rollback;
\echo 0012_share_links smoke: all checks passed
