-- Bird: API mode, paid beta on invitation (birds/web/api_*.py, docs/API.md). To apply on the Bird project
-- after 0003_accounts, 0004_local_beta and the Studio migration (renumber at merge if needed).
--
-- Conventions of 0001: private schema `bird`, row level security on and no policy, nothing granted to anon or
-- authenticated; every function is security definer with an empty search_path and executable by service_role only
-- (the server's secret key). Every owner column cascades on auth.users deletion.
--
-- * bird.api_beta: the allowlist, by e-mail like bird.beta_access (Bird local): the owner grants an address in the
--   SQL editor, the person may sign up before or after.
-- * bird.api_beta_requests: the waitlist (« Demander l'accès »).
-- * bird.api_keys: one row per key; only the HMAC of the key is stored (pepper on the server), never the key.
-- * bird.wallets + bird.wallet_ledger: prepaid credits. The balance never goes below 0; the ledger is append-only
--   (an update, a delete or a truncate raises, except the account's deletion) and the balance only moves through the
--   wallet functions (a trigger), never by a direct update; service_role has no direct write on either table. Each
--   API call holds its estimated cost under a ref of its own (the request id), then settles once at the real cost:
--   a refund of the difference, or a debit of the overrun up to the balance. A ref already settled is never held
--   again. A key's daily cap is checked in the hold against what the key spent today. bird_api_gc settles at 0 the
--   holds a crash left open.
-- * bird.wallet_closures: when an account is forgotten, its remaining credits as one anonymous row (no owner, no
--   e-mail), for the accounts once credits are paid.
-- * bird.api_idempotency: the Idempotency-Key of a request: the body's hash, its state, the run id and the credits
--   charged; never the body nor the answer. Purged after 24 h.
create schema if not exists bird;

create table if not exists bird.api_beta (
  email text primary key check (char_length(email) between 3 and 254 and email = lower(email)),
  granted_at timestamptz not null default now(),
  note text check (note is null or char_length(note) <= 200),
  revoked_at timestamptz
);

create table if not exists bird.api_beta_requests (
  user_id uuid primary key references auth.users (id) on delete cascade,
  created_at timestamptz not null default now(),
  use_case text check (use_case is null or char_length(use_case) <= 500),
  lang text not null default 'fr' check (lang in ('fr', 'en'))
);

create table if not exists bird.api_keys (
  id uuid primary key default gen_random_uuid(),
  owner uuid not null references auth.users (id) on delete cascade,
  key_hash text not null unique check (key_hash ~ '^[0-9a-f]{64}$'),
  prefix text not null check (char_length(prefix) between 8 and 40),
  label text check (label is null or char_length(label) <= 60),
  mode text not null default 'live' check (mode in ('live', 'test')),
  rate_per_min int check (rate_per_min is null or rate_per_min between 1 and 600),
  daily_cap bigint check (daily_cap is null or daily_cap >= 0),
  created_at timestamptz not null default now(),
  last_used_on date,
  expires_at timestamptz,
  revoked_at timestamptz
);
create index if not exists api_keys_owner on bird.api_keys (owner);

create table if not exists bird.wallets (
  owner uuid primary key references auth.users (id) on delete cascade,
  balance bigint not null default 0 check (balance >= 0),
  updated_at timestamptz not null default now()
);

create table if not exists bird.wallet_ledger (
  id bigserial primary key,
  owner uuid not null references auth.users (id) on delete cascade,
  delta bigint not null,
  reason text not null check (reason in ('grant', 'hold', 'settle_refund', 'admin_debit')),
  ref text not null check (char_length(ref) between 1 and 160),
  key_prefix text check (key_prefix is null or char_length(key_prefix) <= 40),
  key_id uuid,  -- the API key of a hold and its settle line (the daily cap); no foreign key: the ledger is append-only
  note text check (note is null or char_length(note) <= 200),
  created_at timestamptz not null default now(),
  unique (owner, reason, ref)
);
create index if not exists wallet_ledger_owner_at on bird.wallet_ledger (owner, created_at desc);
create index if not exists wallet_ledger_key_day on bird.wallet_ledger (key_id, created_at) where key_id is not null;
create index if not exists wallet_ledger_open_holds on bird.wallet_ledger (created_at) where reason = 'hold';

create table if not exists bird.wallet_closures (
  id bigserial primary key,
  balance_left bigint not null check (balance_left >= 0),
  closed_at timestamptz not null default now()
);

create table if not exists bird.api_idempotency (
  owner uuid not null references auth.users (id) on delete cascade,
  key text not null check (key ~ '^[A-Za-z0-9_-]{8,128}$'),
  body_sha256 text not null check (body_sha256 ~ '^[0-9a-f]{64}$'),
  state text not null check (state in ('running', 'done')),
  run_id text check (run_id is null or char_length(run_id) <= 80),
  charged bigint,
  created_at timestamptz not null default now(),
  primary key (owner, key)
);
create index if not exists api_idempotency_created on bird.api_idempotency (created_at);

alter table bird.api_beta enable row level security;
alter table bird.api_beta_requests enable row level security;
alter table bird.api_keys enable row level security;
alter table bird.wallets enable row level security;
alter table bird.wallet_ledger enable row level security;
alter table bird.api_idempotency enable row level security;
alter table bird.wallet_closures enable row level security;
revoke all on schema bird from public, anon, authenticated;
revoke all on all tables in schema bird from public, anon, authenticated;
revoke all on all sequences in schema bird from public, anon, authenticated;
-- the server's secret key reaches the wallet through the functions below only (they run as their owner)
revoke insert, update, delete, truncate on bird.wallets, bird.wallet_ledger, bird.wallet_closures from service_role;

-- The ledger is append-only. A delete passes only for the account's deletion: the cascade from auth.users (the
-- owner row is already gone when the cascade runs) or public.bird_forget (which sets bird.forget for its
-- transaction).
create or replace function bird.wallet_ledger_append_only()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
  if tg_op = 'DELETE' and (
    current_setting('bird.forget', true) = 'on'
    or not exists (select 1 from auth.users u where u.id = old.owner)
  ) then
    return old;
  end if;
  raise exception 'bird.wallet_ledger is append-only';
end;
$$;

drop trigger if exists wallet_ledger_append_only on bird.wallet_ledger;
create trigger wallet_ledger_append_only
  before update or delete on bird.wallet_ledger
  for each row execute function bird.wallet_ledger_append_only();

create or replace function bird.wallet_no_truncate()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
  raise exception 'bird.wallet_ledger and bird.wallets cannot be truncated';
end;
$$;

drop trigger if exists wallet_ledger_no_truncate on bird.wallet_ledger;
create trigger wallet_ledger_no_truncate before truncate on bird.wallet_ledger
  for each statement execute function bird.wallet_no_truncate();
drop trigger if exists wallets_no_truncate on bird.wallets;
create trigger wallets_no_truncate before truncate on bird.wallets
  for each statement execute function bird.wallet_no_truncate();

-- The balance moves only inside the wallet functions (each sets bird.wallet_fn for its transaction), so it always
-- matches the ledger lines they write; a direct update raises.
create or replace function bird.wallets_guard()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
  if new.balance is distinct from old.balance and coalesce(current_setting('bird.wallet_fn', true), '') <> 'on' then
    raise exception 'bird.wallets.balance changes through the wallet functions only';
  end if;
  return new;
end;
$$;

drop trigger if exists wallets_guard on bird.wallets;
create trigger wallets_guard before update on bird.wallets
  for each row execute function bird.wallets_guard();

-- ------------------------------------------------------------------ allowlist and waitlist

create or replace function public.bird_api_beta_grant(addr text, why text default null)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  mail text := lower(btrim(coalesce(addr, '')));
begin
  if mail !~ '^[^@\s]+@[^@\s]+\.[^@\s]+$' then
    raise exception 'bad email';
  end if;
  insert into bird.api_beta (email, note) values (mail, left(why, 200))
  on conflict (email) do update
    set revoked_at = null, granted_at = now(), note = coalesce(excluded.note, bird.api_beta.note);
  return jsonb_build_object('ok', true, 'email', mail);
end;
$$;

-- Revoking the beta revokes the person's keys too (they stop working within the server's 60 s check cache).
create or replace function public.bird_api_beta_revoke(addr text)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  mail text := lower(btrim(coalesce(addr, '')));
  n int := 0;
begin
  update bird.api_beta set revoked_at = now() where email = mail and revoked_at is null;
  update bird.api_keys k set revoked_at = now()
   where k.revoked_at is null and k.owner in (select u.id from auth.users u where lower(u.email) = mail);
  get diagnostics n = row_count;
  return jsonb_build_object('ok', true, 'keys_revoked', n);
end;
$$;

create or replace function public.bird_api_request_access(uid uuid, use_case text, lang text)
returns text
language plpgsql
security definer
set search_path = ''
as $$
begin
  if not exists (select 1 from auth.users where id = uid) then
    raise exception 'unknown user';
  end if;
  insert into bird.api_beta_requests (user_id, use_case, lang)
  values (uid, nullif(left(btrim(coalesce(use_case, '')), 500), ''), case when lang = 'en' then 'en' else 'fr' end)
  on conflict (user_id) do update set use_case = coalesce(excluded.use_case, bird.api_beta_requests.use_case);
  return 'requested';
end;
$$;

-- internal: is this person on the allowlist now
create or replace function bird.api_beta_of(uid uuid)
returns boolean
language sql
stable
security definer
set search_path = ''
as $$
  select exists (
    select 1 from bird.api_beta b join auth.users u on lower(u.email) = b.email
     where u.id = uid and b.revoked_at is null
  );
$$;

-- ------------------------------------------------------------------ keys

create or replace function public.bird_api_key_issue(
  uid uuid, hash text, prefix text, label text, mode text, expires_at timestamptz
)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  active int;
  row_ bird.api_keys;
begin
  if not bird.api_beta_of(uid) then
    return jsonb_build_object('ok', false, 'code', 'beta_required');
  end if;
  perform 1 from auth.users where id = uid for update;  -- one issue at a time per person: the cap holds
  select count(*) into active from bird.api_keys k
   where k.owner = uid and k.revoked_at is null and (k.expires_at is null or k.expires_at > now());
  if active >= 5 then
    return jsonb_build_object('ok', false, 'code', 'too_many_keys');
  end if;
  insert into bird.api_keys (owner, key_hash, prefix, label, mode, expires_at)
  values (uid, hash, prefix, nullif(left(btrim(coalesce(label, '')), 60), ''),
          case when mode = 'test' then 'test' else 'live' end, expires_at)
  returning * into row_;
  return jsonb_build_object('ok', true, 'id', row_.id, 'prefix', row_.prefix, 'label', row_.label,
                            'mode', row_.mode, 'created_at', row_.created_at, 'expires_at', row_.expires_at);
end;
$$;

create or replace function public.bird_api_key_check(hash text)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  k bird.api_keys;
begin
  select * into k from bird.api_keys where key_hash = hash;
  if not found then
    return jsonb_build_object('known', false);
  end if;
  if k.revoked_at is null and (k.last_used_on is null or k.last_used_on < current_date) then
    update bird.api_keys set last_used_on = current_date where id = k.id;  -- at most once a day
  end if;
  return jsonb_build_object(
    'known', true,
    'revoked', k.revoked_at is not null,
    'expired', k.expires_at is not null and k.expires_at <= now(),
    'beta', bird.api_beta_of(k.owner),
    'owner', k.owner,
    'key_id', k.id,
    'prefix', k.prefix,
    'mode', k.mode,
    'rate_per_min', k.rate_per_min,
    'daily_cap', k.daily_cap
  );
end;
$$;

create or replace function public.bird_api_key_revoke(uid uuid, key_id uuid)
returns boolean
language plpgsql
security definer
set search_path = ''
as $$
begin
  update bird.api_keys set revoked_at = coalesce(revoked_at, now()) where id = key_id and owner = uid;
  return found;
end;
$$;

-- ------------------------------------------------------------------ wallet

drop function if exists public.bird_wallet_hold(uuid, bigint, text, text);  -- an earlier draft
-- Holds `amount` under `ref` (one ref per attempt: the request id). Refused: a ref already settled (never held twice),
-- the key's daily cap (what the key spent today + amount), a balance too low.
create or replace function public.bird_wallet_hold(
  uid uuid, amount bigint, ref text, key_prefix text, key_id uuid default null, daily_cap bigint default null
)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  bal bigint;
  spent bigint;
begin
  if amount is null or amount < 0 or ref is null or char_length(ref) not between 1 and 160 then
    raise exception 'bad hold';
  end if;
  insert into bird.wallets (owner) values (uid) on conflict (owner) do nothing;
  select balance into bal from bird.wallets where owner = uid for update;
  if exists (select 1 from bird.wallet_ledger l where l.owner = uid and l.reason = 'hold' and l.ref = bird_wallet_hold.ref) then
    if exists (select 1 from bird.wallet_ledger l
                where l.owner = uid and l.reason = 'settle_refund' and l.ref = bird_wallet_hold.ref) then
      return jsonb_build_object('ok', false, 'balance', bal, 'replay', true, 'code', 'ref_used');
    end if;
    return jsonb_build_object('ok', true, 'balance', bal, 'replay', true);
  end if;
  if bird_wallet_hold.key_id is not null and daily_cap is not null then
    select coalesce(-sum(l.delta), 0) into spent from bird.wallet_ledger l
     where l.key_id = bird_wallet_hold.key_id and l.reason in ('hold', 'settle_refund')
       and l.created_at >= date_trunc('day', now() at time zone 'utc') at time zone 'utc';
    if spent + amount > daily_cap then
      return jsonb_build_object('ok', false, 'balance', bal, 'replay', false, 'code', 'daily_cap');
    end if;
  end if;
  if bal < amount then
    return jsonb_build_object('ok', false, 'balance', bal, 'replay', false);
  end if;
  perform set_config('bird.wallet_fn', 'on', true);
  update bird.wallets set balance = balance - amount, updated_at = now() where owner = uid returning balance into bal;
  perform set_config('bird.wallet_fn', 'off', true);
  insert into bird.wallet_ledger (owner, delta, reason, ref, key_prefix, key_id)
  values (uid, -amount, 'hold', bird_wallet_hold.ref, left(key_prefix, 40), bird_wallet_hold.key_id);
  return jsonb_build_object('ok', true, 'balance', bal, 'replay', false);
end;
$$;

-- Settles a hold at the real cost, once per ref: refunds hold - actual, or debits the overrun (actual - hold) up to
-- the balance, never below 0. One 'settle_refund' line whose delta is hold - charged (negative for an overrun).
create or replace function public.bird_wallet_settle(uid uuid, ref text, actual bigint)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  h bird.wallet_ledger;
  held bigint;
  back bigint;
  charged bigint;
  bal bigint;
begin
  select balance into bal from bird.wallets where owner = uid for update;
  select * into h from bird.wallet_ledger l
   where l.owner = uid and l.reason = 'hold' and l.ref = bird_wallet_settle.ref;
  if not found then
    return jsonb_build_object('balance', coalesce(bal, 0), 'charged', 0, 'settled', false);
  end if;
  held := -h.delta;
  select l.delta into back from bird.wallet_ledger l
   where l.owner = uid and l.reason = 'settle_refund' and l.ref = bird_wallet_settle.ref;
  if found then
    return jsonb_build_object('balance', bal, 'charged', held - back, 'settled', true, 'replay', true);
  end if;
  charged := least(greatest(coalesce(actual, 0), 0), held + bal);
  back := held - charged;
  perform set_config('bird.wallet_fn', 'on', true);
  update bird.wallets set balance = balance + back, updated_at = now() where owner = uid returning balance into bal;
  perform set_config('bird.wallet_fn', 'off', true);
  insert into bird.wallet_ledger (owner, delta, reason, ref, key_id)
  values (uid, back, 'settle_refund', bird_wallet_settle.ref, h.key_id);
  return jsonb_build_object('balance', bal, 'charged', charged, 'settled', true, 'replay', false);
end;
$$;

-- Holds a crash or a deploy left open (no settle line after `older_than_s` seconds) are refunded in full.
create or replace function public.bird_wallet_settle_stale(older_than_s int default 3600)
returns int
language plpgsql
security definer
set search_path = ''
as $$
declare
  h record;
  n int := 0;
begin
  for h in
    select l.owner, l.ref, l.delta, l.key_id from bird.wallet_ledger l
     where l.reason = 'hold' and l.created_at < now() - make_interval(secs => greatest(older_than_s, 600))
       and not exists (select 1 from bird.wallet_ledger s
                        where s.owner = l.owner and s.reason = 'settle_refund' and s.ref = l.ref)
     order by l.id
     limit 1000
  loop
    perform 1 from bird.wallets where owner = h.owner for update;
    perform set_config('bird.wallet_fn', 'on', true);
    update bird.wallets set balance = balance - h.delta, updated_at = now() where owner = h.owner;
    perform set_config('bird.wallet_fn', 'off', true);
    insert into bird.wallet_ledger (owner, delta, reason, ref, key_id, note)
    values (h.owner, -h.delta, 'settle_refund', h.ref, h.key_id, 'stale');
    n := n + 1;
  end loop;
  return n;
end;
$$;

create or replace function public.bird_wallet_get(uid uuid, n int)
returns jsonb
language sql
stable
security definer
set search_path = ''
as $$
  select jsonb_build_object(
    'balance', coalesce((select balance from bird.wallets where owner = uid), 0),
    'ledger', coalesce((
      select jsonb_agg(jsonb_build_object('at', l.created_at, 'delta', l.delta, 'reason', l.reason, 'ref', l.ref,
                                          'key_prefix', l.key_prefix, 'note', l.note) order by l.id desc)
        from (select * from bird.wallet_ledger where owner = uid order by id desc limit greatest(1, least(n, 200))) l
    ), '[]'::jsonb)
  );
$$;

-- The owner tops up (or debits, amount < 0) from the SQL editor: `select public.bird_wallet_grant('<uuid>', 1000,
-- 'crédits bêta pilote X');`. The balance never goes below 0. Returns the new balance.
create or replace function public.bird_wallet_grant(uid uuid, amount bigint, note text default null)
returns bigint
language plpgsql
security definer
set search_path = ''
as $$
declare
  bal bigint;
  d bigint;
begin
  if amount is null or amount = 0 then
    raise exception 'amount must not be zero';
  end if;
  if not exists (select 1 from auth.users where id = uid) then
    raise exception 'unknown user';
  end if;
  insert into bird.wallets (owner) values (uid) on conflict (owner) do nothing;
  select balance into bal from bird.wallets where owner = uid for update;
  d := case when amount > 0 then amount else -least(-amount, bal) end;
  perform set_config('bird.wallet_fn', 'on', true);
  update bird.wallets set balance = balance + d, updated_at = now() where owner = uid returning balance into bal;
  perform set_config('bird.wallet_fn', 'off', true);
  insert into bird.wallet_ledger (owner, delta, reason, ref, note)
  values (uid, d, case when amount > 0 then 'grant' else 'admin_debit' end,
          'admin:' || gen_random_uuid()::text, left(note, 200));
  return bal;
end;
$$;

-- ------------------------------------------------------------------ idempotency

-- Claims an Idempotency-Key: {state: 'new'} (claimed now), {state: 'running'}, {state: 'done', run_id, charged}, or
-- {state: 'conflict'} (the same key with another body).
create or replace function public.bird_api_idem_claim(uid uuid, k text, body_hash text)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  r bird.api_idempotency;
begin
  delete from bird.api_idempotency where created_at < now() - interval '24 hours';
  insert into bird.api_idempotency (owner, key, body_sha256, state) values (uid, k, body_hash, 'running')
  on conflict (owner, key) do nothing;
  if found then
    return jsonb_build_object('state', 'new');
  end if;
  select * into r from bird.api_idempotency where owner = uid and key = k;
  if r.body_sha256 <> body_hash then
    return jsonb_build_object('state', 'conflict');
  end if;
  return jsonb_build_object('state', r.state, 'run_id', r.run_id, 'charged', r.charged);
end;
$$;

-- done: the outcome (run id, credits charged); release: a run that failed before any answer frees its key
create or replace function public.bird_api_idem_finish(uid uuid, k text, outcome text, run_id text, charged bigint)
returns boolean
language plpgsql
security definer
set search_path = ''
as $$
begin
  if outcome = 'release' then
    delete from bird.api_idempotency where owner = uid and key = k and state = 'running';
  else
    update bird.api_idempotency set state = 'done', run_id = left(bird_api_idem_finish.run_id, 80),
           charged = bird_api_idem_finish.charged
     where owner = uid and key = k;
  end if;
  return found;
end;
$$;

create or replace function public.bird_api_gc()
returns int
language plpgsql
security definer
set search_path = ''
as $$
declare
  n int;
begin
  -- idempotency rows: done after 24 h; a 'running' row a crash left behind after 1 h
  delete from bird.api_idempotency
   where created_at < now() - interval '24 hours' or (state = 'running' and created_at < now() - interval '1 hour');
  get diagnostics n = row_count;
  return n + public.bird_wallet_settle_stale(3600);
end;
$$;

-- ------------------------------------------------------------------ the account page (Settings « Clés API »)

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
                                          'expires_at', k.expires_at, 'revoked_at', k.revoked_at)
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

-- ------------------------------------------------------------------ the right to be forgotten
-- 0003_accounts' bird_forget, extended with the API rows (same body for the earlier tables).
create or replace function public.bird_forget(uid uuid)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
begin
  perform set_config('bird.forget', 'on', true);
  -- the remaining credits stay in the accounts as one anonymous row (no owner, no e-mail)
  insert into bird.wallet_closures (balance_left)
  select w.balance from bird.wallets w where w.owner = uid and w.balance > 0;
  delete from bird.api_idempotency where owner = uid;
  delete from bird.wallet_ledger where owner = uid;
  delete from bird.wallets where owner = uid;
  delete from bird.api_keys where owner = uid;
  delete from bird.api_beta_requests where user_id = uid;
  delete from bird.api_beta where email = (select lower(email) from auth.users where id = uid);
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
    'public.bird_api_beta_grant(text, text)',
    'public.bird_api_beta_revoke(text)',
    'public.bird_api_request_access(uuid, text, text)',
    'bird.api_beta_of(uuid)',
    'public.bird_api_key_issue(uuid, text, text, text, text, timestamptz)',
    'public.bird_api_key_check(text)',
    'public.bird_api_key_revoke(uuid, uuid)',
    'public.bird_wallet_hold(uuid, bigint, text, text, uuid, bigint)',
    'public.bird_wallet_settle(uuid, text, bigint)',
    'public.bird_wallet_settle_stale(int)',
    'public.bird_wallet_get(uuid, int)',
    'public.bird_wallet_grant(uuid, bigint, text)',
    'public.bird_api_idem_claim(uuid, text, text)',
    'public.bird_api_idem_finish(uuid, text, text, text, bigint)',
    'public.bird_api_gc()',
    'public.bird_api_status(uuid)',
    'public.bird_forget(uuid)',
    'bird.wallet_ledger_append_only()',
    'bird.wallet_no_truncate()',
    'bird.wallets_guard()'
  ] loop
    execute format('revoke all on function %s from public, anon, authenticated', f);
  end loop;
  foreach f in array array[
    'public.bird_api_beta_grant(text, text)',
    'public.bird_api_beta_revoke(text)',
    'public.bird_api_request_access(uuid, text, text)',
    'public.bird_api_key_issue(uuid, text, text, text, text, timestamptz)',
    'public.bird_api_key_check(text)',
    'public.bird_api_key_revoke(uuid, uuid)',
    'public.bird_wallet_hold(uuid, bigint, text, text, uuid, bigint)',
    'public.bird_wallet_settle(uuid, text, bigint)',
    'public.bird_wallet_settle_stale(int)',
    'public.bird_wallet_get(uuid, int)',
    'public.bird_wallet_grant(uuid, bigint, text)',
    'public.bird_api_idem_claim(uuid, text, text)',
    'public.bird_api_idem_finish(uuid, text, text, text, bigint)',
    'public.bird_api_gc()',
    'public.bird_api_status(uuid)',
    'public.bird_forget(uuid)'
  ] loop
    execute format('grant execute on function %s to service_role', f);
  end loop;
end;
$$;
