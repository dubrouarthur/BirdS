-- Bird: « Bird Ads » (birds/web/ads.py, docs/ADS.md). Contextual sponsored cards under an answer, sold in credits:
-- 1 credit per display, 3 per click. Off unless BIRD_ADS=1.
--
-- What is stored:
--   - bird.ad_campaigns: the advertiser's name, the card's title and text (plain text), its https link, its
--     keywords (normalised by the server: lower case, no accent), its language, its status
--     (pending -> active / paused / rejected: the owner validates every campaign before any display) and its
--     credit balance, with the totals of displays, clicks and credits spent;
--   - bird.ad_daily: displays, clicks and credits per campaign and per day (the console's counters);
--   - bird.ad_events: one row per charged (token nonce, kind), kept two days, ONLY to charge a display or a click
--     once. A nonce is a random value of the server: it names no person, no address and no conversation.
-- What is never stored: the message that matched, the keyword that matched, an address, an account, a cookie.
--
-- Same conventions as 0003/0004/0006/0007/0008/0012/0013: private schema `bird`, row level security ON and no
-- policy for anon or authenticated (no browser ever reads these tables: the page goes through Bird's server), one
-- security-definer entry point with an empty search_path, executable by service_role only.
create schema if not exists bird;

create table if not exists bird.ad_campaigns (
  id uuid primary key default gen_random_uuid(),
  advertiser text not null check (char_length(advertiser) between 1 and 40),
  title text not null check (char_length(title) between 1 and 60),
  body text not null check (char_length(body) between 1 and 140),
  url text not null check (url ~ '^https://[a-z0-9.-]+([/?#][^\s<>"''`\\]*)?$' and char_length(url) <= 300),
  keywords text[] not null check (cardinality(keywords) between 2 and 20),
  lang text not null default 'both' check (lang in ('fr', 'en', 'both')),
  status text not null default 'pending' check (status in ('pending', 'active', 'paused', 'rejected')),
  balance integer not null default 0 check (balance >= 0),
  views bigint not null default 0,
  clicks bigint not null default 0,
  spent bigint not null default 0,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index if not exists ad_campaigns_status on bird.ad_campaigns (status);

create table if not exists bird.ad_daily (
  campaign_id uuid not null references bird.ad_campaigns (id) on delete cascade,
  day date not null,
  views integer not null default 0,
  clicks integer not null default 0,
  spent integer not null default 0,
  primary key (campaign_id, day)
);

create table if not exists bird.ad_events (
  nonce text not null check (char_length(nonce) between 8 and 64),
  kind text not null check (kind in ('view', 'click')),
  at timestamptz not null default now(),
  primary key (nonce, kind)
);
create index if not exists ad_events_at on bird.ad_events (at);

alter table bird.ad_campaigns enable row level security;
alter table bird.ad_daily enable row level security;
alter table bird.ad_events enable row level security;
-- deny by default, explicitly: the two client roles get nothing, the server's role goes through the function below
revoke all on bird.ad_campaigns from public, anon, authenticated;
revoke all on bird.ad_daily from public, anon, authenticated;
revoke all on bird.ad_events from public, anon, authenticated;

-- One entry point, one operation per call:
--   active  {min_balance}                     the campaigns that may be served (active, enough credits)
--   charge  {id, nonce, kind, cost, day}      a display (1) or a click (3), once per (nonce, kind), never below zero
--   list    {}                                every campaign with its counters (the owner's console)
--   create  {advertiser, title, text, url, keywords, lang}      always `pending`, balance 0
--   update  {id, advertiser, title, text, url, keywords, lang}
--   status  {id, status}
--   grant   {id, credits}                     credits given (or taken back) by the owner; never below zero
create or replace function public.bird_ads(op text, args jsonb)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  r bird.ad_campaigns;
  v_id uuid;
  v_kind text;
  v_cost integer;
  v_charged integer;
  v_day date;
  v_n integer;
  v_keywords text[];
begin
  args := coalesce(args, '{}'::jsonb);
  if op not in ('active', 'charge', 'list', 'create', 'update', 'status', 'grant') then
    raise exception 'bad_request';
  end if;

  if op = 'active' then
    return jsonb_build_object('ok', true, 'rows', coalesce((
      select jsonb_agg(public.bird_ads_row(c) order by c.created_at desc, c.id)
      from bird.ad_campaigns c
      where c.status = 'active' and c.balance >= greatest(coalesce((args->>'min_balance')::integer, 3), 1)
    ), '[]'::jsonb));
  end if;

  if op = 'list' then
    return jsonb_build_object('ok', true, 'rows', coalesce((
      select jsonb_agg(public.bird_ads_row(c) order by c.created_at desc, c.id)
      from bird.ad_campaigns c
    ), '[]'::jsonb));
  end if;

  if op = 'create' then
    select coalesce(array_agg(k), '{}') into v_keywords from jsonb_array_elements_text(coalesce(args->'keywords', '[]'::jsonb)) k;
    insert into bird.ad_campaigns (advertiser, title, body, url, keywords, lang)
    values (args->>'advertiser', args->>'title', args->>'text', args->>'url', v_keywords, coalesce(args->>'lang', 'both'))
    returning * into r;
    return jsonb_build_object('ok', true, 'row', public.bird_ads_row(r));
  end if;

  v_id := (args->>'id')::uuid;

  if op = 'charge' then
    v_kind := args->>'kind';
    v_cost := (args->>'cost')::integer;
    v_day := coalesce((args->>'day')::date, (now() at time zone 'utc')::date);
    if v_kind not in ('view', 'click') or v_cost is null or v_cost < 0 or v_cost > 100 then
      raise exception 'bad_request';
    end if;
    select * into r from bird.ad_campaigns where id = v_id for update;
    if not found or r.status <> 'active' then
      return jsonb_build_object('ok', false, 'charged', 0, 'balance', coalesce(r.balance, 0), 'replay', false, 'url', null);
    end if;
    insert into bird.ad_events (nonce, kind) values (args->>'nonce', v_kind) on conflict do nothing;
    get diagnostics v_n = row_count;
    if v_n = 0 then
      return jsonb_build_object('ok', true, 'charged', 0, 'balance', r.balance, 'replay', true, 'url', r.url);
    end if;
    v_charged := least(v_cost, r.balance);
    update bird.ad_campaigns
       set balance = balance - v_charged, spent = spent + v_charged,
           views = views + (v_kind = 'view')::integer, clicks = clicks + (v_kind = 'click')::integer
     where id = v_id
     returning * into r;
    insert into bird.ad_daily (campaign_id, day, views, clicks, spent)
    values (v_id, v_day, (v_kind = 'view')::integer, (v_kind = 'click')::integer, v_charged)
    on conflict (campaign_id, day) do update
      set views = bird.ad_daily.views + excluded.views, clicks = bird.ad_daily.clicks + excluded.clicks,
          spent = bird.ad_daily.spent + excluded.spent;
    -- a token lives half an hour: two days of nonces are more than enough to refuse a replay
    delete from bird.ad_events where at < now() - interval '2 days';
    return jsonb_build_object('ok', true, 'charged', v_charged, 'balance', r.balance, 'replay', false, 'url', r.url);
  end if;

  if op = 'update' then
    select coalesce(array_agg(k), '{}') into v_keywords from jsonb_array_elements_text(coalesce(args->'keywords', '[]'::jsonb)) k;
    update bird.ad_campaigns
       set advertiser = args->>'advertiser', title = args->>'title', body = args->>'text', url = args->>'url',
           keywords = v_keywords, lang = coalesce(args->>'lang', 'both'), updated_at = now()
     where id = v_id
     returning * into r;
  elsif op = 'status' then
    update bird.ad_campaigns set status = args->>'status', updated_at = now() where id = v_id returning * into r;
  else  -- grant
    update bird.ad_campaigns
       set balance = greatest(0, balance + (args->>'credits')::integer), updated_at = now()
     where id = v_id
     returning * into r;
  end if;
  if not found then
    return jsonb_build_object('ok', false, 'code', 'not_found');
  end if;
  return jsonb_build_object('ok', true, 'row', public.bird_ads_row(r));
end;
$$;

-- a campaign as the server reads it (the column `body` is the card's `text`)
create or replace function public.bird_ads_row(c bird.ad_campaigns)
returns jsonb
language sql
stable
set search_path = ''
as $$
  select jsonb_build_object('id', c.id, 'advertiser', c.advertiser, 'title', c.title, 'text', c.body, 'url', c.url,
    'keywords', to_jsonb(c.keywords), 'lang', c.lang, 'status', c.status, 'balance', c.balance, 'views', c.views,
    'clicks', c.clicks, 'spent', c.spent, 'created_at', c.created_at);
$$;

revoke all on function public.bird_ads(text, jsonb) from public, anon, authenticated;
revoke all on function public.bird_ads_row(bird.ad_campaigns) from public, anon, authenticated;
grant execute on function public.bird_ads(text, jsonb) to service_role;
grant execute on function public.bird_ads_row(bird.ad_campaigns) to service_role;
