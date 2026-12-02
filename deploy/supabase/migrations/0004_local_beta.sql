-- Bird local in closed beta (docs/LOCAL.md § « Bêta fermée »): only signed-in people on the allowlist may install
-- Bird local and use the hosted services it relies on (the search relay).
--   bird.beta_access    the allowlist, by email (an address can be granted before its account exists)
--   bird.beta_requests  the waitlist: who asked, when, an optional message (the email stays in auth.users)
--   bird.local_installs one row per installed Bird local: the hash of its relay token (never the token), revocable
-- Row level security on, no policy: only the server's secret key, through the functions below. Admin: SQL in the
-- dashboard (select public.bird_beta_grant('x@y.fr', 'note'); select public.bird_beta_revoke('x@y.fr');).

create table if not exists bird.beta_access (
  email text primary key check (email = lower(email) and char_length(email) between 3 and 254),
  granted_at timestamptz not null default now(),
  note text check (note is null or char_length(note) <= 200),
  revoked_at timestamptz
);

create table if not exists bird.beta_requests (
  user_id uuid primary key references auth.users (id) on delete cascade,
  created_at timestamptz not null default now(),
  message text check (message is null or char_length(message) <= 500)
);

create table if not exists bird.local_installs (
  id uuid primary key default gen_random_uuid(),
  owner uuid not null references auth.users (id) on delete cascade,
  token_hash text not null unique check (token_hash ~ '^[0-9a-f]{64}$'),
  ticket text not null unique check (char_length(ticket) between 4 and 64),
  label text check (label is null or char_length(label) <= 80),
  created_at timestamptz not null default now(),
  last_used_on date,
  revoked_at timestamptz
);
create index if not exists local_installs_owner on bird.local_installs (owner);

alter table bird.beta_access enable row level security;
alter table bird.beta_requests enable row level security;
alter table bird.local_installs enable row level security;
revoke all on all tables in schema bird from public, anon, authenticated;

-- {"email", "allowed", "requested"} for one person (the allowlist is by email: read from auth.users here)
create or replace function public.bird_beta_status(uid uuid)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  mail text;
begin
  select lower(email) into mail from auth.users where id = uid;
  if mail is null then
    return jsonb_build_object('email', null, 'allowed', false, 'requested', false);
  end if;
  return jsonb_build_object(
    'email', mail,
    'allowed', exists (select 1 from bird.beta_access where email = mail and revoked_at is null),
    'requested', exists (select 1 from bird.beta_requests where user_id = uid)
  );
end;
$$;

-- the waitlist: once per person (asking again keeps the first date, updates the message)
create or replace function public.bird_beta_request(uid uuid, msg text)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
begin
  insert into bird.beta_requests (user_id, message) values (uid, nullif(left(coalesce(msg, ''), 500), ''))
  on conflict (user_id) do update set message = coalesce(excluded.message, bird.beta_requests.message);
  return jsonb_build_object('ok', true);
end;
$$;

-- a new installation: its token hash, the install ticket it came from (used once), a label; 20 live ones at most
create or replace function public.bird_relay_issue(uid uuid, hash text, tkt text, lbl text)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
begin
  if (select count(*) from bird.local_installs where owner = uid and revoked_at is null) >= 20 then
    return jsonb_build_object('ok', false, 'why', 'too_many');
  end if;
  insert into bird.local_installs (owner, token_hash, ticket, label)
  values (uid, hash, tkt, nullif(left(coalesce(lbl, ''), 80), ''))
  on conflict (ticket) do nothing;
  if not found then
    return jsonb_build_object('ok', false, 'why', 'ticket_used');
  end if;
  return jsonb_build_object('ok', true);
end;
$$;

-- an installation's relay token: whose, still allowed, revoked; the day of use noted (once a day)
create or replace function public.bird_relay_check(hash text)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  li bird.local_installs;
  mail text;
begin
  select * into li from bird.local_installs where token_hash = hash;
  if not found then
    return jsonb_build_object('known', false);
  end if;
  select lower(email) into mail from auth.users where id = li.owner;
  if li.revoked_at is null and li.last_used_on is distinct from current_date then
    update bird.local_installs set last_used_on = current_date where id = li.id;
  end if;
  return jsonb_build_object(
    'known', true,
    'owner', li.owner,
    'email', mail,
    'revoked', li.revoked_at is not null,
    'allowed', exists (select 1 from bird.beta_access where email = mail and revoked_at is null)
  );
end;
$$;

-- admin (dashboard SQL): grant, revoke (also revokes that person's installations)
create or replace function public.bird_beta_grant(addr text, why text default null)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
begin
  insert into bird.beta_access (email, note) values (lower(trim(addr)), why)
  on conflict (email) do update set revoked_at = null, granted_at = now(), note = coalesce(excluded.note, bird.beta_access.note);
  return jsonb_build_object('ok', true, 'email', lower(trim(addr)));
end;
$$;

create or replace function public.bird_beta_revoke(addr text)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  n integer;
begin
  update bird.beta_access set revoked_at = now() where email = lower(trim(addr)) and revoked_at is null;
  update bird.local_installs set revoked_at = now()
   where revoked_at is null and owner in (select id from auth.users where lower(email) = lower(trim(addr)));
  get diagnostics n = row_count;
  return jsonb_build_object('ok', true, 'installs_revoked', n);
end;
$$;

-- everything Bird keeps about one person (accounts: 0003), now with the waitlist and the installations
create or replace function public.bird_forget(uid uuid)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
begin
  delete from bird.usage_daily where user_id = uid;
  delete from bird.beta_requests where user_id = uid;
  delete from bird.local_installs where owner = uid;
  delete from bird.profiles where id = uid;
  return jsonb_build_object('ok', true);
end;
$$;

revoke all on function public.bird_beta_status(uuid) from public, anon, authenticated;
revoke all on function public.bird_beta_request(uuid, text) from public, anon, authenticated;
revoke all on function public.bird_relay_issue(uuid, text, text, text) from public, anon, authenticated;
revoke all on function public.bird_relay_check(text) from public, anon, authenticated;
revoke all on function public.bird_beta_grant(text, text) from public, anon, authenticated;
revoke all on function public.bird_beta_revoke(text) from public, anon, authenticated;
revoke all on function public.bird_forget(uuid) from public, anon, authenticated;
grant execute on function public.bird_beta_status(uuid) to service_role;
grant execute on function public.bird_beta_request(uuid, text) to service_role;
grant execute on function public.bird_relay_issue(uuid, text, text, text) to service_role;
grant execute on function public.bird_relay_check(text) to service_role;
grant execute on function public.bird_beta_grant(text, text) to service_role;
grant execute on function public.bird_beta_revoke(text) to service_role;
grant execute on function public.bird_forget(uuid) to service_role;
