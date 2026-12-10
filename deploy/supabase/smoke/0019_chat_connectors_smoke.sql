-- Smoke test of 0019_chat_connectors.sql on a throwaway Postgres (never production): save / list / secrets /
-- delete, the per-person limit, another person sees nothing, the compare-and-replace of an OAuth refresh, the account
-- cascade, the client roles locked out (RLS on, no policy, no grant).
--   initdb + pg_ctl start (a scratch cluster), then:
--   psql -v ON_ERROR_STOP=1 -c "create role anon nologin; create role authenticated nologin;
--        create role service_role nologin; create schema auth; create table auth.users (id uuid primary key);
--        create schema studio; grant usage on schema studio to service_role;"
--   psql -v ON_ERROR_STOP=1 -f deploy/supabase/migrations/0019_chat_connectors.sql   (twice: it is idempotent)
--   psql -v ON_ERROR_STOP=1 -f deploy/supabase/smoke/0019_chat_connectors_smoke.sql
-- Everything runs in one transaction rolled back at the end.
\set ON_ERROR_STOP 1
begin;
insert into auth.users (id) values ('55555555-5555-4555-8555-555555555555'), ('66666666-6666-4666-8666-666666666666');
set local role service_role;
do $$
declare
  a constant uuid := '55555555-5555-4555-8555-555555555555';
  b constant uuid := '66666666-6666-4666-8666-666666666666';
  r jsonb;
  i int;
  spec jsonb := '{"id":"c-0123456789abcdef","label":"Carnet","url":"https://carnet.example.com/mcp","auth":{"kind":"oauth"},"about":{"publisher":"x","source":"bird"},"tools":[{"name":"search_notes"}]}';
begin
  r := public.bird_connectors('save', a, jsonb_build_object('connector', spec, 'token_sealed', 'bsk1.first'));
  assert (r->>'ok')::boolean, 'save ' || r::text;
  r := public.bird_connectors('list', a, '{}');
  assert jsonb_array_length(r->'connectors') = 1 and (r->'connectors'->0->>'has_secret')::boolean, 'list ' || r::text;
  assert r::text not like '%bsk1.first%', 'the list never carries the secret';
  r := public.bird_connectors('list', b, '{}');
  assert jsonb_array_length(r->'connectors') = 0, 'b sees nothing of a';
  r := public.bird_connectors('secrets', b, '{"ids":["c-0123456789abcdef"]}');
  assert r->'secrets' = '{}'::jsonb, 'b reads no secret of a';
  r := public.bird_connectors('secrets', a, '{"ids":["c-0123456789abcdef"]}');
  assert r->'secrets'->>'c-0123456789abcdef' = 'bsk1.first', 'secrets ' || r::text;
  -- an OAuth refresh: compare and replace
  r := public.bird_connectors('swap_secret', a, '{"id":"c-0123456789abcdef","old":"bsk1.first","new":"bsk1.second"}');
  assert (r->>'ok')::boolean, 'swap ' || r::text;
  r := public.bird_connectors('swap_secret', a, '{"id":"c-0123456789abcdef","old":"bsk1.first","new":"bsk1.third"}');
  assert not (r->>'ok')::boolean and r->>'current' = 'bsk1.second', 'a stale swap loses ' || r::text;
  -- save again: replaced, never doubled
  r := public.bird_connectors('save', a, jsonb_build_object('connector', spec || '{"label":"Carnet 2"}', 'token_sealed', 'bsk1.x'));
  r := public.bird_connectors('list', a, '{}');
  assert jsonb_array_length(r->'connectors') = 1 and r->'connectors'->0->>'label' = 'Carnet 2', 'upsert ' || r::text;
  -- the limit: 20 per person
  for i in 1..19 loop
    r := public.bird_connectors('save', a, jsonb_build_object('connector', spec || jsonb_build_object('id', 'c-' || lpad(i::text, 16, '0'))));
  end loop;
  begin
    r := public.bird_connectors('save', a, jsonb_build_object('connector', spec || '{"id":"c-ffffffffffffffff"}'));
    raise exception 'the 21st connector was saved';
  exception when others then
    assert sqlerrm like 'limit_connectors%', 'limit: ' || sqlerrm;
  end;
  -- a token in clear is refused by the table itself
  begin
    r := public.bird_connectors('save', b, jsonb_build_object('connector', spec, 'token_sealed', 'ghp_cleartoken'));
    raise exception 'a token in clear was saved';
  exception when check_violation then
    null;
  end;
  r := public.bird_connectors('delete', a, '{"id":"c-0123456789abcdef"}');
  r := public.bird_connectors('list', a, '{}');
  assert jsonb_array_length(r->'connectors') = 19, 'delete ' || r::text;
end;
$$;
reset role;
-- the client roles: no table, no function
set local role authenticated;
do $$
begin
  begin
    perform 1 from studio.chat_connectors;
    raise exception 'authenticated read the table';
  exception when insufficient_privilege then
    null;
  end;
  begin
    perform public.bird_connectors('list', '55555555-5555-4555-8555-555555555555', '{}');
    raise exception 'authenticated called the function';
  exception when insufficient_privilege then
    null;
  end;
end;
$$;
reset role;
-- the account goes, its connectors go
delete from auth.users where id = '55555555-5555-4555-8555-555555555555';
do $$
begin
  assert (select count(*) from studio.chat_connectors where owner = '55555555-5555-4555-8555-555555555555') = 0, 'cascade';
end;
$$;
rollback;
\echo 0019_chat_connectors smoke: all checks passed
