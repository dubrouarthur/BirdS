-- Smoke test of 0013_projects.sql (after 0012_share_links.sql) on a throwaway Postgres (never production): put / get /
-- list / delete (tombstone), last write wins, the per-person quota, another person sees nothing, the rekey page,
-- bird_forget removing the projects AND the shared links, the client roles locked out (RLS on, no policy, no grant).
-- Same set-up as 0012_share_links_smoke.sql, then every migration in order, then:
--   psql -v ON_ERROR_STOP=1 -f deploy/supabase/smoke/0013_projects_smoke.sql
-- Everything runs in one transaction rolled back at the end.
\set ON_ERROR_STOP 1
begin;
insert into auth.users (id, email) values ('33333333-3333-4333-8333-333333333333','a@example.org'), ('44444444-4444-4444-8444-444444444444','b@example.org');
set local role service_role;
do $$
declare
  a constant uuid := '33333333-3333-4333-8333-333333333333';
  b constant uuid := '44444444-4444-4444-8444-444444444444';
  r jsonb;
begin
  r := public.bird_projects('proj_put', a, jsonb_build_object('id','pAAAA1','updated',10,'key_id','k1','body',encode('x'::bytea,'base64'),'max_projects',2));
  assert (r->>'ok')::boolean, 'put ' || r::text;
  r := public.bird_projects('proj_put', a, jsonb_build_object('id','pAAAA1','updated',5,'key_id','k1','body','eA=='));
  assert r->>'code' = 'conflict', 'older write loses ' || r::text;
  r := public.bird_projects('proj_put', a, jsonb_build_object('id','pAAAA2','updated',10,'key_id','k1','body','eA==','max_projects',2));
  r := public.bird_projects('proj_put', a, jsonb_build_object('id','pAAAA3','updated',10,'key_id','k1','body','eA==','max_projects',2));
  assert r->>'code' = 'quota', 'quota ' || r::text;
  r := public.bird_projects('proj_list', b, '{}');
  assert jsonb_array_length(r->'items') = 0, 'b sees nothing of a';
  r := public.bird_projects('proj_get', a, '{"id":"pAAAA1"}');
  assert r->'item'->>'body' = encode('x'::bytea,'base64'), 'get ' || r::text;
  r := public.bird_projects('proj_delete', a, '{"id":"pAAAA2","updated":20}');
  r := public.bird_projects('proj_list', a, '{}');
  assert (select count(*) from jsonb_array_elements(r->'items') x where (x->>'deleted')::boolean) = 1, 'tombstone';
  r := public.bird_projects('proj_rekey_page', null, '{"active":"k2","limit":10}');
  assert (r->>'left')::int = 1, 'rekey page ' || r::text;
  -- bird_forget removes projects and shared links
  r := public.bird_share('create', a, jsonb_build_object('id','DDDDDDDDDDDDDDDDDDDDDD','conv_id','c1','expires',null,'n',2,'key_id','k1','meta','bQ==','body','Yg=='));
  assert (r->>'ok')::boolean, 'share ' || r::text;
  r := public.bird_forget(a);
end $$;
reset role;
-- client roles locked out
do $$ declare a constant uuid := '33333333-3333-4333-8333-333333333333'; begin
  assert not exists (select 1 from bird.ws_projects where user_id = a), 'forget projects';
  assert not exists (select 1 from bird.share_links where user_id = a), 'forget shares';
  assert not exists (select 1 from bird.share_daily where user_id = a), 'forget share_daily';
  assert not has_function_privilege('anon', 'public.bird_projects(text, uuid, jsonb)', 'execute'), 'anon exec projects';
  assert not has_function_privilege('authenticated', 'public.bird_projects(text, uuid, jsonb)', 'execute'), 'auth exec projects';
  assert not has_function_privilege('authenticated', 'public.bird_share(text, uuid, jsonb)', 'execute'), 'auth exec share';
  assert not has_function_privilege('anon', 'public.bird_forget(uuid)', 'execute'), 'anon forget';
  assert not has_table_privilege('authenticated', 'bird.ws_projects', 'select'), 'auth select projects';
  assert not has_table_privilege('anon', 'bird.share_links', 'select'), 'anon select shares';
  assert (select relrowsecurity from pg_class where oid = 'bird.ws_projects'::regclass), 'rls projects';
  assert (select relrowsecurity from pg_class where oid = 'bird.share_links'::regclass), 'rls shares';
  assert (select relrowsecurity from pg_class where oid = 'bird.share_daily'::regclass), 'rls share_daily';
  assert not exists (select 1 from pg_policies where schemaname = 'bird' and tablename in ('ws_projects','share_links','share_daily')), 'no policies';
end $$;
rollback;
\echo projects smoke: all checks passed
