-- Bird's engine (docs/audit/2026-12-12/engine-everywhere-DESIGN.md § 3.2, birds/engine/store.py): the store of one
-- engine turn. Bird's tools run on Bird's server when the engine calls them over MCP; the chat draws each card from
-- the tool's RESULT, kept here under (turn id, call id), never from the model's text. The MCP call and the chat's
-- stream do not run on the same serverless instance: this store is how they meet.
--
-- What is stored, per turn:
--   - engine.sessions: the turn's session (who: an HMAC key of the account computed by the server, never an address
--     nor the account id; the conversation, the machine, the mode, the allowed tools, the person's words for the
--     guards, the state the server holds: taint, effects, pages found and read, pending consent), SEALED by Bird's
--     server (AES-256-GCM, BIRD_DATA_KEY kept out of this database, the associated data binding the owner's key, the
--     kind and the turn id); its version (merges with a compare-and-swap), its expiry (2 h at most) and whether its
--     token was revoked, in clear;
--   - engine.calls: one sealed record per tool call (the step, the card, the files' keys, the text the model got);
--     the status (done | error | pending | denied) in clear. Insert-only: a retried call keeps its first result;
--     a pending one (waiting for the person's consent) may be replaced once Bird ran or refused it;
--   - engine.files: the files Bird's tools made or the person attached for the turn, sealed; 25 MB per turn (the
--     server's limit, checked here under a row lock; 100 MB is the hard ceiling whatever the server asks);
--   - engine.leases: one acting tool of a turn at a time (a lease that ends by itself);
--   - engine.hits: the turn's calls of the last minute (the per-turn rate limit).
-- Every row of a turn goes 24 hours after the turn started (op `purge`, and at each new session). Deleting an
-- account or a conversation: the server calls `wipe_owner` (the owner's key is an HMAC only the server can compute,
-- so public.bird_forget cannot find these rows; the 24-hour purge is the backstop).
--
-- Same conventions as 0012/0024: private schema `engine`, row level security ON and no policy (no browser reads
-- these tables: only Bird's server, by the function below), `revoke all` for the client roles, one
-- security-definer entry point with an empty search_path, executable by service_role only. bytea crosses JSON as
-- base64. Idempotent.
create schema if not exists engine;

create table if not exists engine.sessions (
  tid text primary key check (tid ~ '^[a-z2-7]{26}$'),
  owner text not null check (owner ~ '^[a-z]{1,4}-[a-f0-9]{16,64}$'),
  key_id text not null check (key_id ~ '^[a-z0-9]{1,8}$'),
  body_sealed bytea not null check (octet_length(body_sealed) < 4500000),
  version integer not null default 1 check (version >= 1),
  exp timestamptz not null,
  revoked boolean not null default false,
  created_at timestamptz not null default now()
);
create index if not exists engine_sessions_owner on engine.sessions (owner);
create index if not exists engine_sessions_created on engine.sessions (created_at);

create table if not exists engine.calls (
  tid text not null references engine.sessions (tid) on delete cascade,
  call_id text not null check (call_id ~ '^[A-Za-z0-9_.:-]{1,96}$'),
  key_id text not null check (key_id ~ '^[a-z0-9]{1,8}$'),
  body_sealed bytea not null check (octet_length(body_sealed) < 4500000),
  status text not null check (status in ('done', 'error', 'pending', 'denied')),
  created_at timestamptz not null default now(),
  primary key (tid, call_id)
);

create table if not exists engine.files (
  tid text not null references engine.sessions (tid) on delete cascade,
  fkey text not null check (fkey ~ '^[a-f0-9]{16,64}$'),
  key_id text not null check (key_id ~ '^[a-z0-9]{1,8}$'),
  body_sealed bytea not null check (octet_length(body_sealed) < 34000000),
  size integer not null check (size >= 0 and size <= 25000000),
  created_at timestamptz not null default now(),
  primary key (tid, fkey)
);

create table if not exists engine.leases (
  tid text primary key references engine.sessions (tid) on delete cascade,
  holder text not null check (holder ~ '^[A-Za-z0-9_.:-]{1,96}$'),
  until timestamptz not null
);

create table if not exists engine.hits (
  tid text not null references engine.sessions (tid) on delete cascade,
  at timestamptz not null default clock_timestamp()
);
create index if not exists engine_hits_tid on engine.hits (tid, at);

alter table engine.sessions enable row level security;
alter table engine.calls enable row level security;
alter table engine.files enable row level security;
alter table engine.leases enable row level security;
alter table engine.hits enable row level security;
revoke all on engine.sessions, engine.calls, engine.files, engine.leases, engine.hits from public, anon, authenticated;
revoke all on schema engine from public, anon, authenticated;

-- ops (args):
--   session_put {tid, owner, key_id, body, exp}               -> {ok, version} | exists
--   session_get {tid}                                         -> {tid, owner, key_id, body, version, exp, revoked} | not_found
--   session_cas {tid, version, key_id, body}                  -> {ok, version} | version_conflict | not_found
--   revoke      {tid}                                         -> {ok} | not_found
--   call_put    {tid, call_id, key_id, body, status, replace} -> {ok} | exists | not_found
--   call_get    {tid, call_id}                                -> {call_id, owner, key_id, body, status} | not_found
--   call_list   {tid}                                         -> {items: [{call_id, status, created}]}
--   file_put    {tid, fkey, key_id, body, size, limit}        -> {ok, total} | limit_bytes | not_found
--   file_get    {tid, fkey}                                   -> {key_id, body, size} | not_found
--   lock        {tid, holder, ttl}                            -> {ok} | busy
--   unlock      {tid, holder}                                 -> {ok}
--   hit         {tid, limit}                                  -> {ok, count} | rate_limited
--   wipe_owner  {owner}                                       -> {ok}
--   purge       {}                                            -> {ok, removed}
create or replace function public.bird_engine_calls(op text, args jsonb)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  s engine.sessions;
  c engine.calls;
  f engine.files;
  v_tid text;
  v_n integer;
  v_used bigint;
  v_size bigint;
  v_limit bigint;
  v_version integer;
  v_status text;
begin
  args := coalesce(args, '{}'::jsonb);
  if op is null or op not in ('session_put', 'session_get', 'session_cas', 'revoke', 'call_put', 'call_get',
                              'call_list', 'file_put', 'file_get', 'lock', 'unlock', 'hit', 'wipe_owner', 'purge') then
    raise exception 'bad_request';
  end if;

  if op = 'purge' then
    delete from engine.sessions x where x.created_at < now() - interval '24 hours';
    get diagnostics v_n = row_count;
    return jsonb_build_object('ok', true, 'removed', v_n);
  end if;

  if op = 'wipe_owner' then
    if coalesce(args->>'owner', '') !~ '^[a-z]{1,4}-[a-f0-9]{16,64}$' then
      raise exception 'bad_request';
    end if;
    delete from engine.sessions x where x.owner = args->>'owner';
    return jsonb_build_object('ok', true);
  end if;

  v_tid := coalesce(args->>'tid', '');
  if v_tid !~ '^[a-z2-7]{26}$' then
    raise exception 'bad_request';
  end if;

  if op = 'session_put' then
    delete from engine.sessions x where x.created_at < now() - interval '24 hours';
    insert into engine.sessions (tid, owner, key_id, body_sealed, exp)
    values (v_tid, args->>'owner', args->>'key_id', decode(args->>'body', 'base64'),
            to_timestamp(coalesce((args->>'exp')::bigint, 0)))
    on conflict (tid) do nothing;
    if not found then
      raise exception 'exists';
    end if;
    return jsonb_build_object('ok', true, 'version', 1);
  end if;

  select * into s from engine.sessions x where x.tid = v_tid;
  if not found then
    raise exception 'not_found';
  end if;

  if op = 'session_get' then
    return jsonb_build_object('tid', s.tid, 'owner', s.owner, 'key_id', s.key_id,
      'body', encode(s.body_sealed, 'base64'), 'version', s.version, 'exp', extract(epoch from s.exp)::bigint,
      'revoked', s.revoked);
  end if;

  if op = 'session_cas' then
    update engine.sessions x set key_id = args->>'key_id', body_sealed = decode(args->>'body', 'base64'),
           version = x.version + 1
     where x.tid = v_tid and x.version = coalesce((args->>'version')::integer, -1)
    returning x.version into v_version;
    if not found then
      raise exception 'version_conflict';
    end if;
    return jsonb_build_object('ok', true, 'version', v_version);
  end if;

  if op = 'revoke' then
    update engine.sessions x set revoked = true where x.tid = v_tid;
    delete from engine.leases l where l.tid = v_tid;
    return jsonb_build_object('ok', true);
  end if;

  if op = 'call_put' then
    if coalesce(args->>'call_id', '') !~ '^[A-Za-z0-9_.:-]{1,96}$' then
      raise exception 'bad_request';
    end if;
    v_status := case when args->>'status' in ('done', 'error', 'pending', 'denied') then args->>'status' else 'done' end;
    select * into c from engine.calls x where x.tid = v_tid and x.call_id = args->>'call_id' for update;
    if found then
      if not (coalesce((args->>'replace')::boolean, false) and c.status = 'pending') then
        raise exception 'exists';
      end if;
      update engine.calls x set key_id = args->>'key_id', body_sealed = decode(args->>'body', 'base64'),
             status = v_status
       where x.tid = v_tid and x.call_id = args->>'call_id';
      return jsonb_build_object('ok', true);
    end if;
    insert into engine.calls (tid, call_id, key_id, body_sealed, status)
    values (v_tid, args->>'call_id', args->>'key_id', decode(args->>'body', 'base64'), v_status)
    on conflict (tid, call_id) do nothing;
    if not found then
      raise exception 'exists';
    end if;
    return jsonb_build_object('ok', true);
  end if;

  if op = 'call_get' then
    select * into c from engine.calls x where x.tid = v_tid and x.call_id = args->>'call_id';
    if not found then
      raise exception 'not_found';
    end if;
    return jsonb_build_object('call_id', c.call_id, 'owner', s.owner, 'key_id', c.key_id,
      'body', encode(c.body_sealed, 'base64'), 'status', c.status);
  end if;

  if op = 'call_list' then
    return jsonb_build_object('items', coalesce((
      select jsonb_agg(jsonb_build_object('call_id', x.call_id, 'status', x.status,
               'created', extract(epoch from x.created_at)) order by x.created_at)
        from engine.calls x where x.tid = v_tid), '[]'::jsonb));
  end if;

  if op = 'file_put' then
    if coalesce(args->>'fkey', '') !~ '^[a-f0-9]{16,64}$' then
      raise exception 'bad_request';
    end if;
    perform 1 from engine.sessions x where x.tid = v_tid for update;  -- one file budget check at a time per turn
    v_size := coalesce((args->>'size')::bigint, -1);
    v_limit := least(coalesce(nullif((args->>'limit')::bigint, 0), 100000000), 100000000);
    select coalesce(sum(x.size), 0) into v_used from engine.files x where x.tid = v_tid and x.fkey <> args->>'fkey';
    if v_size < 0 or v_size > 25000000 or v_used + v_size > v_limit then
      raise exception 'limit_bytes';
    end if;
    insert into engine.files (tid, fkey, key_id, body_sealed, size)
    values (v_tid, args->>'fkey', args->>'key_id', decode(args->>'body', 'base64'), v_size)
    on conflict (tid, fkey) do update set key_id = excluded.key_id, body_sealed = excluded.body_sealed,
                                          size = excluded.size;
    return jsonb_build_object('ok', true, 'total', v_used + v_size);
  end if;

  if op = 'file_get' then
    select * into f from engine.files x where x.tid = v_tid and x.fkey = args->>'fkey';
    if not found then
      raise exception 'not_found';
    end if;
    return jsonb_build_object('key_id', f.key_id, 'body', encode(f.body_sealed, 'base64'), 'size', f.size);
  end if;

  if op = 'lock' then
    if coalesce(args->>'holder', '') !~ '^[A-Za-z0-9_.:-]{1,96}$' then
      raise exception 'bad_request';
    end if;
    insert into engine.leases as l (tid, holder, until)
    values (v_tid, args->>'holder',
            clock_timestamp() + make_interval(secs => greatest(1, least(600, coalesce((args->>'ttl')::integer, 180)))))
    on conflict (tid) do update set holder = excluded.holder, until = excluded.until
      where l.holder = excluded.holder or l.until <= clock_timestamp();
    if not found then
      raise exception 'busy';
    end if;
    return jsonb_build_object('ok', true);
  end if;

  if op = 'unlock' then
    delete from engine.leases l where l.tid = v_tid and l.holder = args->>'holder';
    return jsonb_build_object('ok', true);
  end if;

  -- hit: the turn's calls of the last minute
  perform 1 from engine.sessions x where x.tid = v_tid for update;
  delete from engine.hits h where h.tid = v_tid and h.at < clock_timestamp() - interval '60 seconds';
  select count(*) into v_n from engine.hits h where h.tid = v_tid;
  if coalesce((args->>'limit')::integer, 0) > 0 and v_n >= (args->>'limit')::integer then
    raise exception 'rate_limited';
  end if;
  insert into engine.hits (tid) values (v_tid);
  return jsonb_build_object('ok', true, 'count', v_n + 1);
end;
$$;

revoke all on function public.bird_engine_calls(text, jsonb) from public, anon, authenticated;
grant execute on function public.bird_engine_calls(text, jsonb) to service_role;
