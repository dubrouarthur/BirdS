-- Smoke test of 0014_ads.sql on a throwaway Postgres (never production): every operation of public.bird_ads, the
-- single charge per (nonce, kind), the balance that never goes below zero, the daily counters, the statuses and the
-- client roles locked out. Each check raises an exception when it fails. Everything is rolled back at the end.
--
--   initdb + pg_ctl start (a scratch cluster), then:
--   psql -v ON_ERROR_STOP=1 -c "create role anon nologin; create role authenticated nologin;
--        create role service_role nologin;"
--   psql -v ON_ERROR_STOP=1 -f deploy/supabase/migrations/0014_ads.sql   (twice: it is idempotent)
--   psql -v ON_ERROR_STOP=1 -f deploy/supabase/smoke/0014_ads_smoke.sql
\set ON_ERROR_STOP 1
begin;
do $$
declare
  r jsonb;
  id text;
  other text;
  failed boolean;
begin
  -- create: always pending, balance 0; not served
  r := public.bird_ads('create', jsonb_build_object('advertiser', 'Cycles Hirondelle', 'title', 'Le vélo qui aime les côtes',
         'text', 'Essai gratuit de 14 jours.', 'url', 'https://example.org/velo',
         'keywords', jsonb_build_array('velo electrique', 'velo'), 'lang', 'fr'));
  assert (r->>'ok')::boolean and r->'row'->>'status' = 'pending' and (r->'row'->>'balance')::int = 0, 'create: ' || r::text;
  assert r->'row'->>'text' = 'Essai gratuit de 14 jours.' and jsonb_array_length(r->'row'->'keywords') = 2, 'row: ' || r::text;
  id := r->'row'->>'id';
  r := public.bird_ads('active', '{"min_balance": 3}');
  assert jsonb_array_length(r->'rows') = 0, 'pending is not served: ' || r::text;

  -- a charge on a campaign that is not active charges nothing and gives no link
  r := public.bird_ads('charge', jsonb_build_object('id', id, 'nonce', 'nonce-pending-1', 'kind', 'view', 'cost', 1, 'day', '2026-12-09'));
  assert not (r->>'ok')::boolean and (r->>'charged')::int = 0 and r->>'url' is null, 'charge pending: ' || r::text;

  -- active without credits: still not served; with 5 credits: served
  r := public.bird_ads('status', jsonb_build_object('id', id, 'status', 'active'));
  assert r->'row'->>'status' = 'active', 'status: ' || r::text;
  assert jsonb_array_length(public.bird_ads('active', '{"min_balance": 3}')->'rows') = 0, 'no credits, not served';
  r := public.bird_ads('grant', jsonb_build_object('id', id, 'credits', 5));
  assert (r->'row'->>'balance')::int = 5, 'grant: ' || r::text;
  assert jsonb_array_length(public.bird_ads('active', '{"min_balance": 3}')->'rows') = 1, 'served';

  -- a display: 1 credit, once per nonce
  r := public.bird_ads('charge', jsonb_build_object('id', id, 'nonce', 'nonce-aaaa-1', 'kind', 'view', 'cost', 1, 'day', '2026-12-09'));
  assert (r->>'ok')::boolean and (r->>'charged')::int = 1 and (r->>'balance')::int = 4 and not (r->>'replay')::boolean
         and r->>'url' = 'https://example.org/velo', 'view: ' || r::text;
  r := public.bird_ads('charge', jsonb_build_object('id', id, 'nonce', 'nonce-aaaa-1', 'kind', 'view', 'cost', 1, 'day', '2026-12-09'));
  assert (r->>'charged')::int = 0 and (r->>'replay')::boolean and (r->>'balance')::int = 4, 'view replay: ' || r::text;
  -- the click of the same token: 3 credits, once
  r := public.bird_ads('charge', jsonb_build_object('id', id, 'nonce', 'nonce-aaaa-1', 'kind', 'click', 'cost', 3, 'day', '2026-12-09'));
  assert (r->>'charged')::int = 3 and (r->>'balance')::int = 1, 'click: ' || r::text;
  r := public.bird_ads('charge', jsonb_build_object('id', id, 'nonce', 'nonce-aaaa-1', 'kind', 'click', 'cost', 3, 'day', '2026-12-09'));
  assert (r->>'charged')::int = 0 and (r->>'replay')::boolean, 'click replay: ' || r::text;
  -- below 3 credits: not served any more; a last click charges what is left, never below zero
  assert jsonb_array_length(public.bird_ads('active', '{"min_balance": 3}')->'rows') = 0, 'under 3 credits, not served';
  r := public.bird_ads('charge', jsonb_build_object('id', id, 'nonce', 'nonce-bbbb-2', 'kind', 'click', 'cost', 3, 'day', '2026-12-10'));
  assert (r->>'charged')::int = 1 and (r->>'balance')::int = 0, 'never below zero: ' || r::text;

  -- the counters: totals on the campaign, per day in bird.ad_daily
  r := public.bird_ads('list', '{}');
  assert jsonb_array_length(r->'rows') = 1 and (r->'rows'->0->>'views')::int = 1 and (r->'rows'->0->>'clicks')::int = 2
         and (r->'rows'->0->>'spent')::int = 5, 'list: ' || r::text;
  assert (select views = 1 and clicks = 1 and spent = 4 from bird.ad_daily where campaign_id = id::uuid and day = '2026-12-09'), 'daily 1';
  assert (select views = 0 and clicks = 1 and spent = 1 from bird.ad_daily where campaign_id = id::uuid and day = '2026-12-10'), 'daily 2';
  -- nothing but a nonce and a kind is kept per event
  assert (select count(*) = 3 from bird.ad_events), 'events';

  -- update keeps the status and the balance; a grant can be taken back, never below zero
  r := public.bird_ads('update', jsonb_build_object('id', id, 'advertiser', 'Cycles Hirondelle', 'title', 'Nouveau titre',
         'text', 'Nouveau texte.', 'url', 'https://example.org/velo2', 'keywords', jsonb_build_array('velo', 'vae', 'velotaf'), 'lang', 'both'));
  assert r->'row'->>'title' = 'Nouveau titre' and r->'row'->>'status' = 'active' and r->'row'->>'lang' = 'both'
         and jsonb_array_length(r->'row'->'keywords') = 3, 'update: ' || r::text;
  r := public.bird_ads('grant', jsonb_build_object('id', id, 'credits', -50));
  assert (r->'row'->>'balance')::int = 0, 'grant back: ' || r::text;

  -- an unknown campaign
  other := '99999999-9999-4999-8999-999999999999';
  assert not (public.bird_ads('status', jsonb_build_object('id', other, 'status', 'paused'))->>'ok')::boolean, 'unknown status';
  assert not (public.bird_ads('grant', jsonb_build_object('id', other, 'credits', 5))->>'ok')::boolean, 'unknown grant';
  assert not (public.bird_ads('charge', jsonb_build_object('id', other, 'nonce', 'nonce-cccc-3', 'kind', 'view', 'cost', 1))->>'ok')::boolean, 'unknown charge';

  -- the table's own checks: a link that is not https, a status that does not exist, an unknown operation
  failed := false;
  begin
    perform public.bird_ads('create', jsonb_build_object('advertiser', 'X', 'title', 'T', 'text', 'B',
              'url', 'http://example.org', 'keywords', jsonb_build_array('aa', 'bb')));
  exception when check_violation then failed := true;
  end;
  assert failed, 'http link refused';
  failed := false;
  begin
    perform public.bird_ads('status', jsonb_build_object('id', id, 'status', 'live'));
  exception when check_violation then failed := true;
  end;
  assert failed, 'unknown status refused';
  failed := false;
  begin
    perform public.bird_ads('drop', '{}');
  exception when others then failed := true;
  end;
  assert failed, 'unknown op refused';
end;
$$;

-- row level security is on, without a policy, and the client roles hold nothing
do $$
declare
  t text;
begin
  foreach t in array array['ad_campaigns', 'ad_daily', 'ad_events'] loop
    assert (select relrowsecurity from pg_class where oid = ('bird.' || t)::regclass), t || ': RLS off';
    assert not exists (select 1 from pg_policies where schemaname = 'bird' and tablename = t), t || ': a policy';
    assert not has_table_privilege('anon', 'bird.' || t, 'select'), t || ': anon reads';
    assert not has_table_privilege('authenticated', 'bird.' || t, 'select'), t || ': authenticated reads';
  end loop;
  assert not has_function_privilege('anon', 'public.bird_ads(text, jsonb)', 'execute'), 'anon calls bird_ads';
  assert not has_function_privilege('authenticated', 'public.bird_ads(text, jsonb)', 'execute'), 'authenticated calls bird_ads';
  assert has_function_privilege('service_role', 'public.bird_ads(text, jsonb)', 'execute'), 'service_role cannot call bird_ads';
end;
$$;

-- the server's role goes through the function only
set local role service_role;
select public.bird_ads('list', '{}') ->> 'ok' as service_role_lists;
rollback;
