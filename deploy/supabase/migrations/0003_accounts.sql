-- Bird: free accounts (docs/QUOTAS.md § Comptes). What is stored for a person with an account, and nothing else:
--   - the email address, in Supabase Auth (auth.users), never copied here;
--   - one profile row (tier, creation date, an optional display name);
--   - one row per day of use: how many messages and Mode Agent missions were counted (kept 35 days).
-- No IP address, no conversation, no message content. Deleting the account (auth admin API) cascades to both tables.
-- Everything lives in the private schema `bird` (row level security on, no policy): only the server's secret key,
-- through the functions below, can read or write it.
create schema if not exists bird;

create table if not exists bird.profiles (
  id uuid primary key references auth.users (id) on delete cascade,
  created_at timestamptz not null default now(),
  tier text not null default 'free' check (tier ~ '^[a-z][a-z0-9_]{0,23}$'),
  display_name text check (display_name is null or char_length(display_name) <= 80)
);

create table if not exists bird.usage_daily (
  user_id uuid not null references auth.users (id) on delete cascade,
  day date not null,
  messages integer not null default 0 check (messages >= 0),
  agent integer not null default 0 check (agent >= 0),
  primary key (user_id, day)
);
create index if not exists usage_daily_day on bird.usage_daily (day);

alter table bird.profiles enable row level security;
alter table bird.usage_daily enable row level security;
revoke all on schema bird from public, anon, authenticated;
revoke all on all tables in schema bird from public, anon, authenticated;

-- The person's profile, created at the first call (sign-in): {"tier", "created_at", "display_name"}.
create or replace function public.bird_member(uid uuid)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  p bird.profiles;
begin
  if uid is null then
    raise exception 'bad user';
  end if;
  insert into bird.profiles (id) values (uid) on conflict (id) do nothing;
  select * into p from bird.profiles where id = uid;
  return jsonb_build_object('tier', p.tier, 'created_at', p.created_at, 'display_name', p.display_name);
end;
$$;

-- Count (or read, with 0 and 0) one person's use on one day, atomically, within the caps of their tier:
--   bird_usage(uid, day, dm, da, cap_m, cap_a) -> {"m": messages, "a": missions, "ok": bool, "scope": null|"messages"|"agent"}
-- A positive delta that would pass a cap (> 0) is refused and nothing is counted; a negative delta (a refund) is
-- applied, never below zero. Rows older than 35 days are swept on each call.
create or replace function public.bird_usage(uid uuid, d date, dm integer, da integer, cap_m integer, cap_a integer)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  m integer;
  a integer;
begin
  if uid is null or d is null or dm is null or da is null or abs(dm) > 5 or abs(da) > 5 then
    raise exception 'bad usage';
  end if;
  delete from bird.usage_daily
   where (user_id, day) in (select user_id, day from bird.usage_daily where day < d - 35 limit 200);
  insert into bird.usage_daily (user_id, day) values (uid, d) on conflict (user_id, day) do nothing;
  select messages, agent into m, a from bird.usage_daily where user_id = uid and day = d for update;
  if dm > 0 and coalesce(cap_m, 0) > 0 and m + dm > cap_m then
    return jsonb_build_object('m', m, 'a', a, 'ok', false, 'scope', 'messages');
  end if;
  if da > 0 and coalesce(cap_a, 0) > 0 and a + da > cap_a then
    return jsonb_build_object('m', m, 'a', a, 'ok', false, 'scope', 'agent');
  end if;
  if dm <> 0 or da <> 0 then
    update bird.usage_daily set messages = greatest(0, messages + dm), agent = greatest(0, agent + da)
     where user_id = uid and day = d
     returning messages, agent into m, a;
  end if;
  return jsonb_build_object('m', m, 'a', a, 'ok', true, 'scope', null);
end;
$$;

-- Everything Bird keeps about one person, removed (called before the auth admin API deletes the user, which
-- cascades too: the account is gone even if one of the two steps is missed).
create or replace function public.bird_forget(uid uuid)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
begin
  delete from bird.usage_daily where user_id = uid;
  delete from bird.profiles where id = uid;
  return jsonb_build_object('ok', true);
end;
$$;

revoke all on function public.bird_member(uuid) from public, anon, authenticated;
revoke all on function public.bird_usage(uuid, date, integer, integer, integer, integer) from public, anon, authenticated;
revoke all on function public.bird_forget(uuid) from public, anon, authenticated;
grant execute on function public.bird_member(uuid) to service_role;
grant execute on function public.bird_usage(uuid, date, integer, integer, integer, integer) to service_role;
grant execute on function public.bird_forget(uuid) to service_role;
