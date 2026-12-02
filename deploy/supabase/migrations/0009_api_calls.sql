-- Bird: the call log of the API console (« Bird API » in the app, birds/web/api_calls.py, docs/API.md § 12).
-- To apply after 0006_api_beta_keys_wallet and 0008_workspace (renumber at merge if needed).
--
-- Same conventions as 0001/0006: private schema `bird`, row level security on and no policy, nothing granted to anon
-- or authenticated; every function is security definer with an empty search_path and executable by service_role
-- only (the server's secret key). The owner column cascades on auth.users deletion.
--
-- * bird.api_calls: one row per billed API call, written by the server when the call is settled (api_v1.py). METADATA
--   ONLY: when, which route, which key (id and readable prefix), the HTTP status, the credits charged, the duration,
--   the reasoning level and counts (pages, scanned pages, images). Never the content, the messages, the answers,
--   file names, `metadata` nor the key or its hash. The ref is the request id (also the ref of the ledger lines).
-- * Kept 90 days: public.bird_api_gc (the hourly pg_cron job « bird-api-gc ») deletes older rows.
-- * Read by the owner only: the server passes the signed-in person's id; every accessor filters on it, so a key id
--   or a cursor of someone else's returns nothing.
-- * public.bird_forget deletes them with the rest of the account; public.bird_api_status now also returns each key's
--   daily cap, rate and what it spent today.
create schema if not exists bird;

create table if not exists bird.api_calls (
  id bigserial primary key,
  owner uuid not null references auth.users (id) on delete cascade,
  ref text not null check (char_length(ref) between 1 and 80),
  key_id uuid,  -- no foreign key: the row stays readable after the key is revoked
  key_prefix text check (key_prefix is null or char_length(key_prefix) <= 40),
  mode text not null default 'live' check (mode in ('live', 'test')),
  route text not null check (route in ('run', 'chat.completions', 'documents.extract', 'documents.ask',
                                       'documents.summarize', 'documents.ocr', 'console.try')),
  status smallint not null check (status between 100 and 599),
  credits bigint not null default 0 check (credits >= 0),
  ms int not null default 0 check (ms >= 0),
  level text check (level is null or level in ('auto', 'colibri', 'hirondelle', 'faucon', 'chouette', 'albatros')),
  pages int not null default 0 check (pages between 0 and 100000),
  ocr_pages int not null default 0 check (ocr_pages between 0 and 100000),
  images int not null default 0 check (images between 0 and 1000),
  created_at timestamptz not null default now(),
  constraint api_calls_owner_ref unique (owner, ref)
);
create index if not exists api_calls_owner_id on bird.api_calls (owner, id desc);
create index if not exists api_calls_owner_at on bird.api_calls (owner, created_at);
create index if not exists api_calls_created on bird.api_calls (created_at);

alter table bird.api_calls enable row level security;
revoke all on bird.api_calls from public, anon, authenticated;
revoke all on sequence bird.api_calls_id_seq from public, anon, authenticated;

-- ------------------------------------------------------------------ write (the server, at settle time)

create or replace function public.bird_api_call_log(
  uid uuid, ref text, route text, status int, credits bigint, ms int, level text,
  key_id uuid default null, key_prefix text default null, mode text default 'live',
  pages int default 0, ocr_pages int default 0, images int default 0
)
returns boolean
language plpgsql
security definer
set search_path = ''
as $$
begin
  insert into bird.api_calls (owner, ref, key_id, key_prefix, mode, route, status, credits, ms, level, pages,
                              ocr_pages, images)
  values (uid, left(ref, 80), key_id, left(key_prefix, 40), case when mode = 'test' then 'test' else 'live' end,
          route, least(greatest(coalesce(status, 500), 100), 599), greatest(coalesce(credits, 0), 0),
          least(greatest(coalesce(ms, 0), 0), 86400000), level,
          least(greatest(coalesce(pages, 0), 0), 100000), least(greatest(coalesce(ocr_pages, 0), 0), 100000),
          least(greatest(coalesce(images, 0), 0), 1000))
  on conflict on constraint api_calls_owner_ref do nothing;
  return found;
end;
$$;

-- ------------------------------------------------------------------ read (the owner's console)

-- One page of the owner's calls, newest first: {"rows": [...], "next": <id to pass as `before`> | null}.
-- `before`: the id of the last row of the previous page; `key` and `route` filter (null: all).
create or replace function public.bird_api_calls(uid uuid, lim int, before bigint, key uuid, route text)
returns jsonb
language sql
stable
security definer
set search_path = ''
as $$
  with page as (
    select c.* from bird.api_calls c
     where c.owner = uid
       and (before is null or c.id < before)
       and (bird_api_calls.key is null or c.key_id = bird_api_calls.key)
       and (bird_api_calls.route is null or c.route = bird_api_calls.route)
     order by c.id desc
     limit greatest(1, least(coalesce(lim, 50), 100)) + 1
  ), shown as (
    select * from page order by id desc limit greatest(1, least(coalesce(lim, 50), 100))
  )
  select jsonb_build_object(
    'rows', coalesce((select jsonb_agg(jsonb_build_object(
        'id', s.id, 'at', s.created_at, 'ref', s.ref, 'route', s.route, 'status', s.status, 'credits', s.credits,
        'ms', s.ms, 'level', s.level, 'key_id', s.key_id, 'key_prefix', s.key_prefix, 'mode', s.mode,
        'pages', s.pages, 'ocr_pages', s.ocr_pages, 'images', s.images) order by s.id desc) from shown s), '[]'::jsonb),
    'next', case when (select count(*) from page) > greatest(1, least(coalesce(lim, 50), 100))
                 then (select min(id) from shown) end
  );
$$;

-- The owner's usage over the last `days` UTC days (1..90), optionally for one key and/or one route:
-- {"days": [{"day", "calls", "errors", "credits"}] (every day, zeros included, oldest first),
--  "today"|"d7"|"d30": {"calls", "errors", "credits"}, "p50_ms", "routes": [routes used in 90 days]}
create or replace function public.bird_api_usage(uid uuid, days int, key uuid, route text)
returns jsonb
language sql
stable
security definer
set search_path = ''
as $$
  with span as (
    select greatest(1, least(coalesce(days, 30), 90)) as n,
           (now() at time zone 'utc')::date as today
  ), calls as (
    select c.created_at, (c.created_at at time zone 'utc')::date as day, c.status, c.credits, c.ms
      from bird.api_calls c, span
     where c.owner = uid
       and c.created_at >= (span.today - (greatest(span.n, 30) - 1))::timestamp at time zone 'utc'
       and (bird_api_usage.key is null or c.key_id = bird_api_usage.key)
       and (bird_api_usage.route is null or c.route = bird_api_usage.route)
  ), series as (
    select (span.today - g)::date as day from span, generate_series(0, span.n - 1) g
  ), win as (
    select w.name, w.since from span,
      lateral (values ('today', span.today), ('d7', span.today - 6), ('d30', span.today - 29)) as w(name, since)
  )
  select jsonb_build_object(
    'days', (select jsonb_agg(jsonb_build_object(
               'day', s.day,
               'calls', (select count(*) from calls c where c.day = s.day),
               'errors', (select count(*) from calls c where c.day = s.day and c.status >= 400),
               'credits', (select coalesce(sum(c.credits), 0) from calls c where c.day = s.day)) order by s.day)
             from series s),
    'windows', (select jsonb_object_agg(w.name, jsonb_build_object(
               'calls', (select count(*) from calls c where c.day >= w.since),
               'errors', (select count(*) from calls c where c.day >= w.since and c.status >= 400),
               'credits', (select coalesce(sum(c.credits), 0) from calls c where c.day >= w.since)))
             from win w),
    'p50_ms', (select percentile_disc(0.5) within group (order by c.ms) from calls c, span
                where c.day > span.today - span.n and c.status < 400),
    'routes', coalesce((select jsonb_agg(distinct c.route) from bird.api_calls c where c.owner = uid), '[]'::jsonb)
  );
$$;

-- ------------------------------------------------------------------ keys: the daily cap and today's spend

create or replace function public.bird_api_status(uid uuid)
returns jsonb
language sql
stable
security definer
set search_path = ''
as $$
  select jsonb_build_object(
    'beta', bird.api_beta_of(uid),
    'requested', exists (select 1 from bird.api_beta_requests where user_id = uid),
    'balance', coalesce((select balance from bird.wallets where owner = uid), 0),
    'keys', coalesce((
      select jsonb_agg(jsonb_build_object('id', k.id, 'prefix', k.prefix, 'label', k.label, 'mode', k.mode,
                                          'created_at', k.created_at, 'last_used_on', k.last_used_on,
                                          'expires_at', k.expires_at, 'revoked_at', k.revoked_at,
                                          'daily_cap', k.daily_cap, 'rate_per_min', k.rate_per_min,
                                          'spent_today', (
                                            select coalesce(-sum(l.delta), 0) from bird.wallet_ledger l
                                             where l.key_id = k.id and l.reason in ('hold', 'settle_refund')
                                               and l.created_at >= date_trunc('day', now() at time zone 'utc')
                                                                   at time zone 'utc'))
                       order by k.created_at desc)
        from bird.api_keys k where k.owner = uid
    ), '[]'::jsonb),
    'ledger', coalesce((
      select jsonb_agg(jsonb_build_object('at', l.created_at, 'delta', l.delta, 'reason', l.reason, 'ref', l.ref,
                                          'key_prefix', l.key_prefix, 'note', l.note) order by l.id desc)
        from (select * from bird.wallet_ledger where owner = uid order by id desc limit 20) l
    ), '[]'::jsonb)
  );
$$;

-- ------------------------------------------------------------------ retention: 90 days (hourly job « bird-api-gc »)

create or replace function public.bird_api_gc()
returns int
language plpgsql
security definer
set search_path = ''
as $$
declare
  n int;
  c int;
begin
  -- idempotency rows: done after 24 h; a 'running' row a crash left behind after 1 h
  delete from bird.api_idempotency
   where created_at < now() - interval '24 hours' or (state = 'running' and created_at < now() - interval '1 hour');
  get diagnostics n = row_count;
  -- the call log: 90 days
  delete from bird.api_calls where created_at < now() - interval '90 days';
  get diagnostics c = row_count;
  return n + c + public.bird_wallet_settle_stale(3600);
end;
$$;

-- ------------------------------------------------------------------ the right to be forgotten
-- The production bird_forget (0006 + 0008_workspace: synced conversations, settings, memory, consents) plus the call
-- log. Every block is guarded by to_regclass, so this body is a SUPERSET whatever order the migrations land in:
-- redefining it must never drop another migration's deletions (tests/test_api_console.py checks the list).
create or replace function public.bird_forget(uid uuid)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
begin
  perform set_config('bird.forget', 'on', true);
  if to_regclass('bird.ws_convs') is not null then
    delete from bird.ws_convs where user_id = uid;
    delete from bird.ws_prefs where user_id = uid;
    delete from bird.memory_items where user_id = uid;
    delete from bird.memory_snapshots where user_id = uid;
    delete from bird.memory_state where user_id = uid;
    delete from bird.consents where user_id = uid;
  end if;
  if to_regclass('bird.api_calls') is not null then
    execute 'delete from bird.api_calls where owner = $1' using uid;
  end if;
  if to_regclass('bird.wallets') is not null then
    -- the remaining credits stay in the accounts as one anonymous row (no owner, no e-mail)
    insert into bird.wallet_closures (balance_left)
    select w.balance from bird.wallets w where w.owner = uid and w.balance > 0;
    delete from bird.api_idempotency where owner = uid;
    delete from bird.wallet_ledger where owner = uid;
    delete from bird.wallets where owner = uid;
    delete from bird.api_keys where owner = uid;
    delete from bird.api_beta_requests where user_id = uid;
    delete from bird.api_beta where email = (select lower(email) from auth.users where id = uid);
  end if;
  if to_regclass('bird.usage_daily') is not null then
    execute 'delete from bird.usage_daily where user_id = $1' using uid;
  end if;
  if to_regclass('bird.beta_requests') is not null then
    execute 'delete from bird.beta_requests where user_id = $1' using uid;
  end if;
  if to_regclass('bird.local_installs') is not null then
    execute 'delete from bird.local_installs where owner = $1' using uid;
  end if;
  if to_regclass('bird.profiles') is not null then
    execute 'delete from bird.profiles where id = $1' using uid;
  end if;
  perform set_config('bird.forget', 'off', true);
  return jsonb_build_object('ok', true);
end;
$$;

do $$
declare
  f text;
begin
  foreach f in array array[
    'public.bird_api_call_log(uuid, text, text, int, bigint, int, text, uuid, text, text, int, int, int)',
    'public.bird_api_calls(uuid, int, bigint, uuid, text)',
    'public.bird_api_usage(uuid, int, uuid, text)',
    'public.bird_api_status(uuid)',
    'public.bird_api_gc()',
    'public.bird_forget(uuid)'
  ] loop
    execute format('revoke all on function %s from public, anon, authenticated', f);
    execute format('grant execute on function %s to service_role', f);
  end loop;
end;
$$;
