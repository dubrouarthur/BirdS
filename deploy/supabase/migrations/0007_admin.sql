-- Bird: the owner's console « Administration » (birds/web/admin.py, docs/ADMIN.md). Read and act on the accounts
-- from Bird's server only, with the secret key: the same conventions as 0003/0004/0006 (security definer, empty
-- search_path, revoked from public/anon/authenticated, executable by service_role only).
--
-- What is new here is only READ access across people (lists, counts) and two small writes the SQL editor did by
-- hand (a person's tier, dropping a request). Granting / revoking stays in the existing functions
-- (bird_beta_grant / bird_beta_revoke, bird_api_beta_grant / bird_api_beta_revoke) and deleting an account stays the
-- self-deletion path (bird_forget, then the Auth admin API).
--
-- The API tables (0006) may not exist yet on a project: every function that reads them checks to_regclass first and
-- says `"api": false` instead of failing (plpgsql plans a statement only when it runs).
create schema if not exists bird;

-- ------------------------------------------------------------------ helpers

-- `ilike` pattern of a search typed in the console: lower case, trimmed, % _ and \ escaped, null for « everything »
create or replace function bird.admin_pattern(q text)
returns text
language sql
immutable
set search_path = ''
as $$
  select case when coalesce(btrim(q), '') = '' then null
              else '%' || replace(replace(replace(lower(left(btrim(q), 120)), '\', '\\'), '%', '\%'), '_', '\_') || '%'
         end;
$$;

-- ------------------------------------------------------------------ counts at the top of the console

create or replace function public.bird_admin_overview(today date)
returns jsonb
language plpgsql
stable
security definer
set search_path = ''
as $$
declare
  d date := coalesce(today, current_date);
  res jsonb;
  api jsonb := jsonb_build_object('available', false);
begin
  res := jsonb_build_object(
    'users', (select count(*) from auth.users u where u.deleted_at is null),
    'new_7d', (select count(*) from auth.users u where u.deleted_at is null and u.created_at >= d - 6),
    'active_today', (select count(*) from bird.usage_daily where day = d and (messages > 0 or agent > 0)),
    'active_7d', (select count(distinct user_id) from bird.usage_daily
                   where day between d - 6 and d and (messages > 0 or agent > 0)),
    'pro', (select count(*) from bird.profiles where tier = 'pro'),
    'beta', (select count(*) from bird.beta_access where revoked_at is null),
    'beta_pending', (select count(*) from bird.beta_requests r join auth.users u on u.id = r.user_id
                      where not exists (select 1 from bird.beta_access b
                                         where b.email = lower(u.email) and b.revoked_at is null)),
    'webinar', (select count(*) from bird.webinar_registrations)
  );
  if to_regclass('bird.api_beta') is not null then
    api := jsonb_build_object(
      'available', true,
      'beta', (select count(*) from bird.api_beta where revoked_at is null),
      'pending', (select count(*) from bird.api_beta_requests r join auth.users u on u.id = r.user_id
                   where not exists (select 1 from bird.api_beta b
                                      where b.email = lower(u.email) and b.revoked_at is null)),
      'keys', (select count(*) from bird.api_keys
                where revoked_at is null and (expires_at is null or expires_at > now()))
    );
  end if;
  return res || jsonb_build_object('api', api);
end;
$$;

-- ------------------------------------------------------------------ people

-- One page of accounts, newest first, optionally filtered by a part of the address:
-- {"total", "rows": [{"id", "email", "created_at", "last_sign_in_at", "tier", "last_day", "today_m", "today_a",
--                     "beta", "beta_requested", "api", "api_requested", "keys"}]}
create or replace function public.bird_admin_users(q text, lim integer, off integer, today date)
returns jsonb
language plpgsql
stable
security definer
set search_path = ''
as $$
declare
  pat text := bird.admin_pattern(q);
  d date := coalesce(today, current_date);
  n integer := greatest(1, least(coalesce(lim, 50), 200));
  skip integer := greatest(0, least(coalesce(off, 0), 1000000));
  has_api boolean := to_regclass('bird.api_beta') is not null;
  total integer;
  page_rows jsonb := '[]'::jsonb;
  r record;
  extra jsonb;
begin
  select count(*) into total from auth.users u
   where u.deleted_at is null and (pat is null or lower(coalesce(u.email, '')) like pat);
  for r in
    select u.id, lower(coalesce(u.email, '')) as email, u.created_at, u.last_sign_in_at,
           coalesce(p.tier, 'free') as tier,
           (select max(x.day) from bird.usage_daily x where x.user_id = u.id and (x.messages > 0 or x.agent > 0))
             as last_day,
           coalesce(t.messages, 0) as today_m, coalesce(t.agent, 0) as today_a,
           exists (select 1 from bird.beta_access b where b.email = lower(u.email) and b.revoked_at is null) as beta,
           exists (select 1 from bird.beta_requests br where br.user_id = u.id) as beta_requested
      from auth.users u
      left join bird.profiles p on p.id = u.id
      left join bird.usage_daily t on t.user_id = u.id and t.day = d
     where u.deleted_at is null and (pat is null or lower(coalesce(u.email, '')) like pat)
     order by u.created_at desc, u.id
     limit n offset skip
  loop
    extra := jsonb_build_object('api', false, 'api_requested', false, 'keys', 0);
    if has_api then
      extra := jsonb_build_object(
        'api', exists (select 1 from bird.api_beta b where b.email = r.email and b.revoked_at is null),
        'api_requested', exists (select 1 from bird.api_beta_requests ar where ar.user_id = r.id),
        'keys', (select count(*) from bird.api_keys k
                  where k.owner = r.id and k.revoked_at is null and (k.expires_at is null or k.expires_at > now()))
      );
    end if;
    page_rows := page_rows || jsonb_build_array(jsonb_build_object(
      'id', r.id, 'email', r.email, 'created_at', r.created_at, 'last_sign_in_at', r.last_sign_in_at,
      'tier', r.tier, 'last_day', r.last_day, 'today_m', r.today_m, 'today_a', r.today_a,
      'beta', r.beta, 'beta_requested', r.beta_requested
    ) || extra);
  end loop;
  return jsonb_build_object('total', total, 'rows', page_rows, 'api', has_api);
end;
$$;

-- One person's address (the console acts on an id; grants are by address): null when the account is gone
create or replace function public.bird_admin_email(uid uuid)
returns text
language sql
stable
security definer
set search_path = ''
as $$
  select lower(email) from auth.users where id = uid and deleted_at is null;
$$;

-- A person's tier (effect within the server's 2-minute check): only the tiers the server knows
create or replace function public.bird_admin_set_tier(uid uuid, t text)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
begin
  if t is null or t not in ('free', 'pro') then
    raise exception 'bad tier';
  end if;
  if not exists (select 1 from auth.users where id = uid and deleted_at is null) then
    return jsonb_build_object('ok', false, 'code', 'unknown_user');
  end if;
  insert into bird.profiles (id, tier) values (uid, t)
  on conflict (id) do update set tier = excluded.tier;
  return jsonb_build_object('ok', true, 'tier', t);
end;
$$;

-- ------------------------------------------------------------------ requests (Bird local beta, API beta)

-- Pending requests of one kind ('beta' | 'api'), oldest first (first come, first served):
-- {"available", "total", "rows": [{"id", "email", "created_at", "text", "lang"}]}
create or replace function public.bird_admin_requests(kind text, lim integer, off integer)
returns jsonb
language plpgsql
stable
security definer
set search_path = ''
as $$
declare
  n integer := greatest(1, least(coalesce(lim, 50), 200));
  skip integer := greatest(0, least(coalesce(off, 0), 1000000));
  total integer;
  page_rows jsonb;
begin
  if kind = 'beta' then
    select count(*) into total from bird.beta_requests r join auth.users u on u.id = r.user_id
     where not exists (select 1 from bird.beta_access b where b.email = lower(u.email) and b.revoked_at is null);
    select coalesce(jsonb_agg(x order by x.created_at, x.id), '[]'::jsonb) into page_rows from (
      select r.user_id as id, lower(u.email) as email, r.created_at, r.message as text, null::text as lang
        from bird.beta_requests r join auth.users u on u.id = r.user_id
       where not exists (select 1 from bird.beta_access b where b.email = lower(u.email) and b.revoked_at is null)
       order by r.created_at, r.user_id
       limit n offset skip
    ) x;
    return jsonb_build_object('available', true, 'total', total, 'rows', page_rows);
  elsif kind = 'api' then
    if to_regclass('bird.api_beta_requests') is null then
      return jsonb_build_object('available', false, 'total', 0, 'rows', '[]'::jsonb);
    end if;
    select count(*) into total from bird.api_beta_requests r join auth.users u on u.id = r.user_id
     where not exists (select 1 from bird.api_beta b where b.email = lower(u.email) and b.revoked_at is null);
    select coalesce(jsonb_agg(x order by x.created_at, x.id), '[]'::jsonb) into page_rows from (
      select r.user_id as id, lower(u.email) as email, r.created_at, r.use_case as text, r.lang
        from bird.api_beta_requests r join auth.users u on u.id = r.user_id
       where not exists (select 1 from bird.api_beta b where b.email = lower(u.email) and b.revoked_at is null)
       order by r.created_at, r.user_id
       limit n offset skip
    ) x;
    return jsonb_build_object('available', true, 'total', total, 'rows', page_rows);
  end if;
  raise exception 'bad kind';
end;
$$;

-- Refusing a request: the row goes (the person may ask again later); nothing else changes
create or replace function public.bird_admin_request_drop(kind text, uid uuid)
returns boolean
language plpgsql
security definer
set search_path = ''
as $$
begin
  if kind = 'beta' then
    delete from bird.beta_requests where user_id = uid;
    return found;
  elsif kind = 'api' then
    if to_regclass('bird.api_beta_requests') is null then
      return false;
    end if;
    delete from bird.api_beta_requests where user_id = uid;
    return found;
  end if;
  raise exception 'bad kind';
end;
$$;

-- ------------------------------------------------------------------ API keys

-- Keys across people, live ones first: {"available", "total", "rows": [{"id", "owner", "email", "prefix", "label",
-- "mode", "created_at", "last_used_on", "expires_at", "revoked_at"}]}. Never the hash.
create or replace function public.bird_admin_keys(q text, lim integer, off integer)
returns jsonb
language plpgsql
stable
security definer
set search_path = ''
as $$
declare
  pat text := bird.admin_pattern(q);
  n integer := greatest(1, least(coalesce(lim, 50), 200));
  skip integer := greatest(0, least(coalesce(off, 0), 1000000));
  total integer;
  page_rows jsonb;
begin
  if to_regclass('bird.api_keys') is null then
    return jsonb_build_object('available', false, 'total', 0, 'rows', '[]'::jsonb);
  end if;
  select count(*) into total from bird.api_keys k left join auth.users u on u.id = k.owner
   where pat is null or lower(coalesce(u.email, '')) like pat or lower(k.prefix) like pat;
  select coalesce(jsonb_agg(x order by x.live desc, x.created_at desc), '[]'::jsonb) into page_rows from (
    select k.id, k.owner, lower(u.email) as email, k.prefix, k.label, k.mode, k.created_at, k.last_used_on,
           k.expires_at, k.revoked_at,
           (k.revoked_at is null and (k.expires_at is null or k.expires_at > now())) as live
      from bird.api_keys k left join auth.users u on u.id = k.owner
     where pat is null or lower(coalesce(u.email, '')) like pat or lower(k.prefix) like pat
     order by (k.revoked_at is null and (k.expires_at is null or k.expires_at > now())) desc, k.created_at desc
     limit n offset skip
  ) x;
  return jsonb_build_object('available', true, 'total', total, 'rows', page_rows);
end;
$$;

-- Revoking one key by its id (the person's own route needs their id; the owner's does not): {"ok", "owner"}
create or replace function public.bird_admin_key_revoke(key_id uuid)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  who uuid;
begin
  if to_regclass('bird.api_keys') is null then
    return jsonb_build_object('ok', false);
  end if;
  update bird.api_keys set revoked_at = coalesce(revoked_at, now()) where id = key_id returning owner into who;
  return jsonb_build_object('ok', who is not null, 'owner', who);
end;
$$;

-- ------------------------------------------------------------------ webinar

-- Sign-ups, newest first ({"total", "rows": [{"webinar", "email", "name", "organisation", "lang", "consent_at",
-- "created_at"}]}); up to 5 000 a call for the CSV export
create or replace function public.bird_admin_webinar(q text, lim integer, off integer)
returns jsonb
language plpgsql
stable
security definer
set search_path = ''
as $$
declare
  pat text := bird.admin_pattern(q);
  n integer := greatest(1, least(coalesce(lim, 50), 5000));
  skip integer := greatest(0, least(coalesce(off, 0), 1000000));
  total integer;
  page_rows jsonb;
begin
  select count(*) into total from bird.webinar_registrations w
   where pat is null or w.email like pat or lower(coalesce(w.name, '')) like pat
      or lower(coalesce(w.organisation, '')) like pat;
  select coalesce(jsonb_agg(x order by x.created_at desc, x.email), '[]'::jsonb) into page_rows from (
    select w.webinar, w.email, w.name, w.organisation, w.lang, w.consent_at, w.created_at
      from bird.webinar_registrations w
     where pat is null or w.email like pat or lower(coalesce(w.name, '')) like pat
        or lower(coalesce(w.organisation, '')) like pat
     order by w.created_at desc, w.email
     limit n offset skip
  ) x;
  return jsonb_build_object('total', total, 'rows', page_rows);
end;
$$;

-- ------------------------------------------------------------------ rights

revoke all on function bird.admin_pattern(text) from public, anon, authenticated;
do $$
declare
  f text;
begin
  foreach f in array array[
    'public.bird_admin_overview(date)',
    'public.bird_admin_users(text, integer, integer, date)',
    'public.bird_admin_email(uuid)',
    'public.bird_admin_set_tier(uuid, text)',
    'public.bird_admin_requests(text, integer, integer)',
    'public.bird_admin_request_drop(text, uuid)',
    'public.bird_admin_keys(text, integer, integer)',
    'public.bird_admin_key_revoke(uuid)',
    'public.bird_admin_webinar(text, integer, integer)'
  ] loop
    execute format('revoke all on function %s from public, anon, authenticated', f);
    execute format('grant execute on function %s to service_role', f);
  end loop;
end;
$$;
