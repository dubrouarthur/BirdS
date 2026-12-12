-- Smoke test of 0025_studio_poc_links.sql on a throwaway Postgres (never production): every operation of
-- public.bird_poc_links, the atomic daily cap and the visitor's cap, revocation (content wiped, id kept: « gone »),
-- expiry, the limits on making links, the sealed comment, bird_forget and the client roles locked out.
--
--   psql -v ON_ERROR_STOP=1 -c "create role anon nologin; create role authenticated nologin;
--        create role service_role nologin; create schema auth; create table auth.users (id uuid primary key);"
--   psql -v ON_ERROR_STOP=1 -f deploy/supabase/migrations/0024_studio_use_cases.sql
--   psql -v ON_ERROR_STOP=1 -f deploy/supabase/migrations/0025_studio_poc_links.sql   (twice: it is idempotent)
--   psql -v ON_ERROR_STOP=1 -f deploy/supabase/smoke/0025_studio_poc_links_smoke.sql
\set ON_ERROR_STOP 1
begin;
insert into auth.users values ('11111111-1111-4111-8111-111111111111'), ('22222222-2222-4222-8222-222222222222');
grant usage on schema bird, studio to service_role;
-- the direct checks below read and age the rows as the server's role (on Supabase, service_role holds these rights
-- and bypasses row level security)
alter role service_role bypassrls;
grant select, insert, update on bird.poc_links to service_role;
grant select on bird.poc_feedback to service_role;
set local role service_role;
do $$
declare
  a constant uuid := '11111111-1111-4111-8111-111111111111';
  b constant uuid := '22222222-2222-4222-8222-222222222222';
  v1 constant text := repeat('a', 32);
  v2 constant text := repeat('b', 32);
  r jsonb;
  i int;
  failed boolean;
begin
  r := public.bird_poc_links('create', a, jsonb_build_object('id', 'AAAAAAAAAAAAAAAAAAAAAA', 'case_id', 'uc-0123abcd',
         'key_id', 'k1', 'snapshot', encode('\x00ff'::bytea, 'base64'), 'docs', 'AA==', 'meta', 'AA==', 'days', 7,
         'max_day', 6));
  assert (r->>'ok')::boolean and (r->>'expires')::float > (r->>'created')::float + 6 * 86400, 'create: ' || r::text;
  r := public.bird_poc_links('get', null, jsonb_build_object('id', 'AAAAAAAAAAAAAAAAAAAAAA', 'count', true));
  assert (r->>'ok')::boolean and decode(r->>'snapshot', 'base64') = '\x00ff'::bytea and (r->>'owner')::uuid = a,
    'get: ' || r::text;
  -- 5 runs per visitor, 6 for the link
  for i in 1..5 loop
    r := public.bird_poc_links('count_run', null, jsonb_build_object('id', 'AAAAAAAAAAAAAAAAAAAAAA', 'visitor', v1));
    assert (r->>'ok')::boolean, 'run ' || i || ': ' || r::text;
  end loop;
  r := public.bird_poc_links('count_run', null, jsonb_build_object('id', 'AAAAAAAAAAAAAAAAAAAAAA', 'visitor', v1));
  assert r->>'code' = 'limit_visitor', 'visitor cap: ' || r::text;
  r := public.bird_poc_links('count_run', null, jsonb_build_object('id', 'AAAAAAAAAAAAAAAAAAAAAA', 'visitor', v2));
  assert (r->>'ok')::boolean, 'another visitor: ' || r::text;
  r := public.bird_poc_links('count_run', null, jsonb_build_object('id', 'AAAAAAAAAAAAAAAAAAAAAA', 'visitor', repeat('c', 32)));
  assert r->>'code' = 'limit_day', 'daily cap: ' || r::text;
  -- feedback, listed by the owner only
  perform public.bird_poc_links('feedback', null, jsonb_build_object('id', 'AAAAAAAAAAAAAAAAAAAAAA', 'thumb', 'up',
          'key_id', 'k1', 'comment', 'AA=='));
  r := public.bird_poc_links('list', a, '{}'::jsonb);
  assert (r->'items'->0->>'runs_total')::int = 6 and (r->'items'->0->>'up')::int = 1
     and (r->'items'->0->>'runs_today')::int = 6 and r->'items'->0->>'state' = 'live', 'list: ' || r::text;
  r := public.bird_poc_links('feedback_list', a, jsonb_build_object('id', 'AAAAAAAAAAAAAAAAAAAAAA'));
  assert jsonb_array_length(r->'items') = 1, 'feedback list: ' || r::text;
  failed := false;
  begin
    perform public.bird_poc_links('feedback_list', b, jsonb_build_object('id', 'AAAAAAAAAAAAAAAAAAAAAA'));
  exception when others then
    failed := sqlerrm = 'not_found';
  end;
  assert failed, 'another owner cannot read the opinions';
  failed := false;
  begin
    perform public.bird_poc_links('revoke', b, jsonb_build_object('id', 'AAAAAAAAAAAAAAAAAAAAAA'));
  exception when others then
    failed := sqlerrm = 'not_found';
  end;
  assert failed, 'another owner cannot revoke';
  -- revoke: content wiped, the id kept, « gone »
  perform public.bird_poc_links('revoke', a, jsonb_build_object('id', 'AAAAAAAAAAAAAAAAAAAAAA'));
  assert (select snapshot_sealed is null and docs_sealed is null and title_sealed is null and revoked_at is not null
            from bird.poc_links where id = 'AAAAAAAAAAAAAAAAAAAAAA'), 'revoked content wiped';
  assert not exists (select 1 from bird.poc_feedback where link_id = 'AAAAAAAAAAAAAAAAAAAAAA'), 'opinions wiped';
  r := public.bird_poc_links('get', null, jsonb_build_object('id', 'AAAAAAAAAAAAAAAAAAAAAA'));
  assert r->>'code' = 'gone', 'gone: ' || r::text;
  r := public.bird_poc_links('get', null, jsonb_build_object('id', 'ZZZZZZZZZZZZZZZZZZZZZZ'));
  assert r->>'code' = 'not_found', 'not found: ' || r::text;
  -- expiry: content wiped at the first ask
  perform public.bird_poc_links('create', a, jsonb_build_object('id', 'BBBBBBBBBBBBBBBBBBBBBB', 'key_id', 'k1',
          'snapshot', 'AA==', 'meta', 'AA=='));
  update bird.poc_links set expires_at = now() - interval '1 second' where id = 'BBBBBBBBBBBBBBBBBBBBBB';
  r := public.bird_poc_links('count_run', null, jsonb_build_object('id', 'BBBBBBBBBBBBBBBBBBBBBB', 'visitor', v1));
  assert r->>'code' = 'expired', 'expired: ' || r::text;
  assert (select snapshot_sealed is null from bird.poc_links where id = 'BBBBBBBBBBBBBBBBBBBBBB'), 'expired wiped';
  -- 5 links made an hour at most
  for i in 1..3 loop
    r := public.bird_poc_links('create', a, jsonb_build_object('id', 'C' || lpad(i::text, 21, '0'), 'key_id', 'k1',
           'snapshot', 'AA==', 'meta', 'AA=='));
    assert (r->>'ok')::boolean, 'create ' || i || ': ' || r::text;
  end loop;
  r := public.bird_poc_links('create', a, jsonb_build_object('id', 'DDDDDDDDDDDDDDDDDDDDDD', 'key_id', 'k1',
         'snapshot', 'AA==', 'meta', 'AA=='));
  assert r->>'code' = 'limit_hour', 'hourly cap: ' || r::text;
  -- revoke_case, kill, wipe
  update bird.poc_links set case_id = 'uc-0123abcd' where id like 'C%';
  r := public.bird_poc_links('revoke_case', a, jsonb_build_object('case_id', 'uc-0123abcd'));
  assert (r->>'n')::int = 3, 'revoke_case: ' || r::text;
  insert into bird.poc_links (id, owner, key_id, snapshot_sealed, title_sealed, expires_at)
    values ('EEEEEEEEEEEEEEEEEEEEEE', b, 'k1', '\x00', '\x00', now() + interval '7 days');
  r := public.bird_poc_links('kill', null, jsonb_build_object('id', 'EEEEEEEEEEEEEEEEEEEEEE'));
  assert (r->>'ok')::boolean, 'kill';
  perform public.bird_poc_links('wipe', a, '{}'::jsonb);
  assert not exists (select 1 from bird.poc_links where owner = a), 'wipe';
end $$;
reset role;
do $$
begin
  assert not has_table_privilege('anon', 'bird.poc_links', 'select'), 'anon cannot read';
  assert not has_table_privilege('authenticated', 'bird.poc_feedback', 'select'), 'authenticated cannot read';
  assert not has_function_privilege('anon', 'public.bird_poc_links(text, uuid, jsonb)', 'execute'), 'anon cannot call';
end $$;
-- bird_forget removes the use cases, their runs and the links
insert into studio.use_cases (owner, id, key_id, body_sealed) values ('22222222-2222-4222-8222-222222222222',
  'uc-forget01', 'k1', '\x00');
insert into bird.poc_links (id, owner, key_id, snapshot_sealed, title_sealed, expires_at)
  values ('FFFFFFFFFFFFFFFFFFFFFF', '22222222-2222-4222-8222-222222222222', 'k1', '\x00', '\x00', now() + interval '7 days');
select public.bird_forget('22222222-2222-4222-8222-222222222222');
do $$
begin
  assert not exists (select 1 from studio.use_cases where id = 'uc-forget01'), 'forget: use cases';
  assert not exists (select 1 from bird.poc_links where id = 'FFFFFFFFFFFFFFFFFFFFFF'), 'forget: links';
end $$;
rollback;
\echo 0025 smoke: ok
