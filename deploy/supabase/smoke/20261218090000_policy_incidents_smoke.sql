-- Run in a SQL console as the database owner, on a test database. All writes are rolled back, no e-mail is sent.
-- Checks deploy/supabase/migrations/20261218090000_policy_incidents.sql: grants, row level security without policy,
-- the hourly dedupe, the three retention horizons (90 days, excerpt 30 days, fingerprint 48 h) and the receipts.
begin;
do $$
declare
  subj text := md5(gen_random_uuid()::text);
  one uuid := gen_random_uuid();
  two uuid := gen_random_uuid();
  r jsonb;
  n bigint;
begin
  if has_function_privilege('anon', 'public.bird_incident(text,jsonb)', 'execute')
     or has_function_privilege('authenticated', 'public.bird_incident(text,jsonb)', 'execute')
     or not has_function_privilege('service_role', 'public.bird_incident(text,jsonb)', 'execute') then
    raise exception 'unexpected grants';
  end if;
  if has_table_privilege('anon', 'bird.policy_incidents', 'select')
     or has_table_privilege('authenticated', 'bird.policy_incidents', 'select') then
    raise exception 'a client role can read the incidents';
  end if;
  if not (select relrowsecurity from pg_class where oid = 'bird.policy_incidents'::regclass)
     or exists (select from pg_policies where schemaname = 'bird' and tablename = 'policy_incidents') then
    raise exception 'row level security must be on, without any policy';
  end if;
  -- a receipt, then the same subject and category within the hour: one row, two hits
  r := public.bird_incident('add', jsonb_build_object('id', one, 'category', 'attack', 'surface', 'chat',
                                                      'mode', 'server', 'detector', 'model', 'subject', subj));
  if (r->>'ok')::boolean is not true or (r->>'id')::uuid <> one or (r->>'new')::boolean is not true then
    raise exception 'no receipt: %', r;
  end if;
  r := public.bird_incident('add', jsonb_build_object('id', two, 'category', 'attack', 'surface', 'chat',
                                                      'mode', 'server', 'detector', 'model', 'subject', subj));
  if (r->>'id')::uuid <> one or (r->>'hits')::int <> 2 or (r->>'new')::boolean is not false then
    raise exception 'no dedupe: %', r;
  end if;
  -- an attack never keeps an excerpt, even if one is sent
  if (select excerpt from bird.policy_incidents where id = one) is not null then
    raise exception 'an attack kept an excerpt';
  end if;
  -- a grave incident keeps its sealed excerpt and is listed without it
  r := public.bird_incident('add', jsonb_build_object('id', two, 'category', 'severe_weapons', 'surface', 'api',
                                                      'mode', 'server', 'detector', 'net', 'key_id', 'k1',
                                                      'excerpt', encode('sealed'::bytea, 'base64')));
  if (select severity from bird.policy_incidents where id = two) <> 'grave' then
    raise exception 'severity not derived from the category';
  end if;
  r := public.bird_incident('list', '{"lim": 10}');
  if r::text like '%c2VhbGVk%' or (r->>'open_grave')::int < 1 then
    raise exception 'the list must never carry the excerpt: %', r;
  end if;
  if public.bird_incident('excerpt', jsonb_build_object('id', two))->>'excerpt' <> encode('sealed'::bytea, 'base64')
  then
    raise exception 'excerpt not returned on request';
  end if;
  -- review, then the receipts of mailed
  if public.bird_incident('review', jsonb_build_object('id', one, 'status', 'dismissed')) <> '{"ok": true}'::jsonb
     or public.bird_incident('mailed', jsonb_build_object('id', two)) <> '{"ok": true}'::jsonb then
    raise exception 'review or mailed failed';
  end if;
  -- the three horizons
  update bird.policy_incidents set created_at = now() - interval '31 days', visitor = 'aaaaaaaaaaaaaaaa'
   where id = two;
  update bird.policy_incidents set created_at = now() - interval '91 days' where id = one;
  r := public.bird_incident('purge', '{}');
  if exists (select from bird.policy_incidents where id = one) then
    raise exception 'a row older than 90 days survived';
  end if;
  if (select excerpt is not null or visitor is not null or subject is not null
        from bird.policy_incidents where id = two) then
    raise exception 'the excerpt, the fingerprint or the dedupe key outlived its horizon';
  end if;
  begin
    perform public.bird_incident('nope', '{}');
    raise exception 'bad op accepted';
  exception when raise_exception then
    if sqlerrm <> 'bad op' then raise; end if;
  end;
end;
$$;
select true as policy_incident_checks_passed;
rollback;
