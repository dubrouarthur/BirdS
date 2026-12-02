-- Bird: the synced workspace and the memory (birds/web/workspace, docs/SYNC.md). Both are opt-in, per person, asked
-- once after sign-in (« Votre espace Bird vous suit partout »), and both can be stopped and erased at any time.
--
-- What is stored, for a person who said yes:
--   - one row per synced conversation: its id, a revision, dates, counts, pin / archive flags in clear; its title
--     (meta) and its body SEALED by Bird's server (AES-256-GCM, BIRD_DATA_KEY, kept out of this database): the
--     database alone reveals no title, no message, no document;
--   - one row of settings (sealed), the memory's notes (each sealed) and the last 3 snapshots of the notes;
--   - the consents given (kind, value, version, when), and per-day counters of memory runs.
-- A deleted conversation leaves a tombstone without content for 90 days (so the other devices delete it too).
--
-- Same conventions as 0003/0004/0006/0007: private schema `bird`, row level security on and no policy, one
-- security-definer entry point with an empty search_path, executable by service_role only. bytea crosses JSON as
-- base64. Deleting the account cascades (auth.users) and bird_forget removes the rows first.
create schema if not exists bird;

alter table bird.profiles
  add column if not exists sync_on boolean,
  add column if not exists sync_decided timestamptz,
  add column if not exists memory_on boolean,
  add column if not exists memory_paused boolean not null default false,
  add column if not exists memory_decided timestamptz,
  add column if not exists ws_epoch integer not null default 0,
  add column if not exists ws_floor bigint not null default 0,
  add column if not exists ws_asked integer not null default 0,
  add column if not exists ws_later_at timestamptz,
  add column if not exists footprint_sync boolean not null default false;

create table if not exists bird.consents (
  n bigint generated always as identity primary key,
  user_id uuid not null references auth.users (id) on delete cascade,
  kind text not null check (kind in ('sync', 'memory')),
  value text not null check (value in ('yes', 'later', 'no')),
  version integer not null,
  at timestamptz not null default now()
);
create index if not exists consents_user on bird.consents (user_id, at);

create sequence if not exists bird.ws_rev;

create table if not exists bird.ws_convs (
  user_id uuid not null references auth.users (id) on delete cascade,
  id text not null check (id ~ '^[A-Za-z0-9_-]{1,80}$'),
  rev bigint not null,
  deleted boolean not null default false,
  updated bigint not null,  -- the client's clock, ms
  created bigint,
  n integer check (n is null or n between 0 and 100000),
  att text not null default '' check (att in ('', 'doc', 'image')),
  pin bigint,
  arch bigint,
  flags_at bigint not null default 0,  -- the client's clock of the last pin / archive / title change (last write wins)
  key_id text check (key_id is null or key_id ~ '^[a-z0-9]{1,8}$'),
  meta bytea check (meta is null or octet_length(meta) < 4096),
  body bytea check (body is null or octet_length(body) < 3500000),
  bytes integer not null default 0,
  server_at timestamptz not null default now(),
  primary key (user_id, id)
);
create index if not exists ws_convs_rev on bird.ws_convs (user_id, rev);
create index if not exists ws_convs_tomb on bird.ws_convs (server_at) where deleted;
create index if not exists ws_convs_key on bird.ws_convs (key_id);

create table if not exists bird.ws_prefs (
  user_id uuid primary key references auth.users (id) on delete cascade,
  rev bigint not null,
  updated bigint not null,
  key_id text not null check (key_id ~ '^[a-z0-9]{1,8}$'),
  body bytea not null check (octet_length(body) < 32768)
);

create table if not exists bird.memory_items (
  user_id uuid not null references auth.users (id) on delete cascade,
  id text not null check (id ~ '^m[A-Za-z0-9_-]{4,24}$'),
  kind text not null check (kind in ('role', 'work', 'tone', 'format', 'language', 'avoid')),
  source text not null check (source in ('bird', 'you')),
  status text not null check (status in ('on', 'paused')),
  key_id text not null check (key_id ~ '^[a-z0-9]{1,8}$'),
  body bytea not null check (octet_length(body) < 1024),
  updated timestamptz not null default now(),
  primary key (user_id, id)
);

create table if not exists bird.memory_state (
  user_id uuid primary key references auth.users (id) on delete cascade,
  rev integer not null default 0,
  last_run timestamptz,
  runs_day date,
  runs integer not null default 0,
  manual_day date
);

create table if not exists bird.memory_snapshots (
  user_id uuid not null references auth.users (id) on delete cascade,
  rev integer not null,
  key_id text not null check (key_id ~ '^[a-z0-9]{1,8}$'),
  body bytea not null check (octet_length(body) < 8192),
  primary key (user_id, rev)
);

create table if not exists bird.memory_runs_daily (
  day date primary key,
  runs integer not null default 0
);

alter table bird.consents enable row level security;
alter table bird.ws_convs enable row level security;
alter table bird.ws_prefs enable row level security;
alter table bird.memory_items enable row level security;
alter table bird.memory_state enable row level security;
alter table bird.memory_snapshots enable row level security;
alter table bird.memory_runs_daily enable row level security;
revoke all on schema bird from public, anon, authenticated;
revoke all on all tables in schema bird from public, anon, authenticated;
revoke all on all sequences in schema bird from public, anon, authenticated;

-- One entry point, one operation per call (like public.bird_studio). `uid` is the account the server authenticated.
-- ops: state | consent | changes | get | put | flags | delete | wipe | prefs_get | prefs_put | export_page |
--      mem_get | mem_set | mem_item_put | mem_item_delete | mem_clear | mem_pause | mem_claim | mem_snapshot |
--      rekey_page | rekey_put (the last two across people: scripts/rekey_workspace.py, uid ignored)
create or replace function public.bird_workspace(op text, uid uuid, args jsonb)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  p bird.profiles;
  c bird.ws_convs;
  v_rev bigint;
  v_base bigint;
  v_size integer;
  v_n integer;
  v_used bigint;
  v_since bigint;
  v_limit integer;
  v_items jsonb;
  v_cursor bigint;
  v_more boolean;
  v_floor bigint;
  v_day date;
  v_cap integer;
  v_runs integer;
  v_mrev integer;
  v_kind text;
  v_val text;
  v_ok boolean;
begin
  args := coalesce(args, '{}'::jsonb);
  if op not in ('rekey_page', 'rekey_put') then
    if uid is null or not exists (select 1 from auth.users u where u.id = uid) then
      raise exception 'not_found: user';
    end if;
    insert into bird.profiles (id) values (uid) on conflict (id) do nothing;
    insert into bird.memory_state (user_id) values (uid) on conflict (user_id) do nothing;
    select * into p from bird.profiles where id = uid;
  end if;

  if op = 'state' then
    return jsonb_build_object(
      'sync_on', p.sync_on, 'sync_decided', p.sync_decided, 'memory_on', p.memory_on,
      'memory_paused', p.memory_paused, 'memory_decided', p.memory_decided, 'ws_epoch', p.ws_epoch,
      'ws_floor', p.ws_floor, 'ws_asked', p.ws_asked, 'ws_later_at', p.ws_later_at,
      'footprint_sync', p.footprint_sync,
      'convs', (select count(*) from bird.ws_convs w where w.user_id = uid and not w.deleted),
      'bytes', (select coalesce(sum(w.bytes), 0) from bird.ws_convs w where w.user_id = uid and not w.deleted),
      'cursor', (select coalesce(max(w.rev), 0) from bird.ws_convs w where w.user_id = uid),
      'prefs_rev', (select coalesce(max(f.rev), 0) from bird.ws_prefs f where f.user_id = uid),
      'mem_rev', (select m.rev from bird.memory_state m where m.user_id = uid),
      'last_run', (select m.last_run from bird.memory_state m where m.user_id = uid),
      'runs_day', (select m.runs_day from bird.memory_state m where m.user_id = uid),
      'manual_day', (select m.manual_day from bird.memory_state m where m.user_id = uid),
      'mem_count', (select count(*) from bird.memory_items i where i.user_id = uid));

  elsif op = 'consent' then
    foreach v_kind in array array['sync', 'memory'] loop
      v_val := args->>v_kind;
      continue when v_val is null or v_val not in ('yes', 'no', 'later');
      insert into bird.consents (user_id, kind, value, version)
      values (uid, v_kind, v_val, coalesce((args->>'version')::integer, 1));
      if v_val = 'later' then
        update bird.profiles set ws_later_at = now() where id = uid;
      elsif v_kind = 'sync' then
        update bird.profiles
           set ws_epoch = ws_epoch + case when coalesce(sync_on, false) and v_val = 'no' then 1 else 0 end,
               sync_on = (v_val = 'yes'), sync_decided = now()
         where id = uid;
      else
        update bird.profiles set memory_on = (v_val = 'yes'), memory_decided = now() where id = uid;
      end if;
    end loop;
    if coalesce((args->>'later')::boolean, false) then
      update bird.profiles set ws_asked = ws_asked + 1 where id = uid;
    end if;
    if args ? 'footprint' then
      update bird.profiles set footprint_sync = coalesce((args->>'footprint')::boolean, false) where id = uid;
    end if;
    return public.bird_workspace('state', uid, '{}'::jsonb);

  elsif op = 'changes' then
    -- sweep up to 200 old tombstones (all people) and raise each owner's floor
    with gone as (
      delete from bird.ws_convs w
       where (w.user_id, w.id) in (select t.user_id, t.id from bird.ws_convs t
                                    where t.deleted and t.server_at < now() - interval '90 days' limit 200)
      returning w.user_id, w.rev
    )
    update bird.profiles pr set ws_floor = greatest(pr.ws_floor, g.top)
      from (select gone.user_id, max(gone.rev) as top from gone group by gone.user_id) g
     where pr.id = g.user_id;
    select ws_floor into v_floor from bird.profiles where id = uid;
    v_since := greatest(0, coalesce((args->>'since')::bigint, 0));
    v_limit := least(200, greatest(1, coalesce((args->>'limit')::integer, 100)));
    if v_since > 0 and v_since < v_floor then
      return jsonb_build_object('reset', true, 'items', '[]'::jsonb, 'cursor', 0, 'more', false, 'epoch', p.ws_epoch);
    end if;
    select coalesce(jsonb_agg(jsonb_build_object('id', x.id, 'rev', x.rev, 'deleted', x.deleted, 'updated', x.updated,
             'created', x.created, 'n', x.n, 'att', x.att, 'pin', x.pin, 'arch', x.arch, 'key_id', x.key_id,
             'meta', case when x.meta is null then null else encode(x.meta, 'base64') end) order by x.rev), '[]'::jsonb),
           max(x.rev)
      into v_items, v_cursor
      from (select * from bird.ws_convs w where w.user_id = uid and w.rev > v_since order by w.rev limit v_limit) x;
    v_more := exists (select 1 from bird.ws_convs w where w.user_id = uid and w.rev > coalesce(v_cursor, v_since));
    return jsonb_build_object('items', v_items, 'cursor', coalesce(v_cursor, v_since), 'more', v_more,
                              'epoch', p.ws_epoch);

  elsif op = 'get' then
    select * into c from bird.ws_convs w where w.user_id = uid and w.id = args->>'id';
    if c.id is null or c.deleted then
      raise exception 'not_found';
    end if;
    return jsonb_build_object('id', c.id, 'rev', c.rev, 'updated', c.updated, 'key_id', c.key_id,
                              'body', encode(c.body, 'base64'), 'meta', encode(c.meta, 'base64'),
                              'created', c.created, 'n', c.n, 'att', c.att, 'pin', c.pin, 'arch', c.arch);

  elsif op = 'put' then
    v_base := coalesce((args->>'base_rev')::bigint, 0);
    select * into c from bird.ws_convs w where w.user_id = uid and w.id = args->>'id' for update;
    if (c.id is not null and not c.deleted and c.rev <> v_base) or ((c.id is null or c.deleted) and v_base <> 0) then
      return jsonb_build_object('ok', false, 'code', 'conflict', 'rev', coalesce(c.rev, 0),
                                'updated', coalesce(c.updated, 0), 'deleted', coalesce(c.deleted, true));
    end if;
    v_size := octet_length(decode(args->>'body', 'base64')) + octet_length(decode(args->>'meta', 'base64'));
    select count(*), coalesce(sum(w.bytes), 0) into v_n, v_used
      from bird.ws_convs w where w.user_id = uid and not w.deleted;
    if ((c.id is null or c.deleted) and v_n + 1 > (args->>'max_convs')::integer)
       or v_used - (case when c.id is not null and not c.deleted then c.bytes else 0 end) + v_size
          > (args->>'max_bytes')::bigint then
      return jsonb_build_object('ok', false, 'code', 'quota', 'convs', v_n, 'bytes', v_used);
    end if;
    v_rev := nextval('bird.ws_rev');
    insert into bird.ws_convs as w (user_id, id, rev, deleted, updated, created, n, att, pin, arch, flags_at, key_id,
                                    meta, body, bytes, server_at)
    values (uid, args->>'id', v_rev, false, (args->>'updated')::bigint, (args->>'created')::bigint,
            (args->>'n')::integer, coalesce(args->>'att', ''), (args->>'pin')::bigint, (args->>'arch')::bigint,
            (args->>'updated')::bigint, args->>'key_id', decode(args->>'meta', 'base64'),
            decode(args->>'body', 'base64'), v_size, now())
    on conflict (user_id, id) do update
      set rev = excluded.rev, deleted = false, updated = excluded.updated, created = excluded.created, n = excluded.n,
          att = excluded.att, pin = excluded.pin, arch = excluded.arch, flags_at = excluded.flags_at,
          key_id = excluded.key_id, meta = excluded.meta, body = excluded.body, bytes = excluded.bytes,
          server_at = now();
    return jsonb_build_object('ok', true, 'rev', v_rev);

  elsif op = 'flags' then
    select * into c from bird.ws_convs w where w.user_id = uid and w.id = args->>'id' for update;
    if c.id is null or c.deleted then
      raise exception 'not_found';
    end if;
    if coalesce((args->>'at')::bigint, 0) >= c.flags_at then
      v_rev := nextval('bird.ws_rev');
      update bird.ws_convs w
         set pin = case when args ? 'pin' then (args->>'pin')::bigint else w.pin end,
             arch = case when args ? 'arch' then (args->>'arch')::bigint else w.arch end,
             meta = case when args ? 'meta' then decode(args->>'meta', 'base64') else w.meta end,
             key_id = case when args ? 'meta' then args->>'key_id' else w.key_id end,
             flags_at = (args->>'at')::bigint, rev = v_rev, server_at = now()
       where w.user_id = uid and w.id = c.id;
      return jsonb_build_object('rev', v_rev);
    end if;
    return jsonb_build_object('rev', c.rev);

  elsif op = 'delete' then
    v_rev := nextval('bird.ws_rev');
    insert into bird.ws_convs as w (user_id, id, rev, deleted, updated, bytes, server_at)
    values (uid, args->>'id', v_rev, true, (extract(epoch from now()) * 1000)::bigint, 0, now())
    on conflict (user_id, id) do update
      set rev = excluded.rev, deleted = true, updated = excluded.updated, created = null, n = null, att = '',
          pin = null, arch = null, key_id = null, meta = null, body = null, bytes = 0, server_at = now();
    return jsonb_build_object('rev', v_rev);

  elsif op = 'wipe' then
    delete from bird.ws_convs w where w.user_id = uid;
    delete from bird.ws_prefs f where f.user_id = uid;
    update bird.profiles
       set ws_floor = nextval('bird.ws_rev'), ws_epoch = ws_epoch + 1,
           sync_on = case when coalesce((args->>'stop')::boolean, true) then false else sync_on end,
           sync_decided = case when coalesce((args->>'stop')::boolean, true) then now() else sync_decided end
     where id = uid
     returning * into p;
    return jsonb_build_object('ok', true, 'epoch', p.ws_epoch);

  elsif op = 'prefs_get' then
    return coalesce((select jsonb_build_object('rev', f.rev, 'updated', f.updated, 'key_id', f.key_id,
                       'body', encode(f.body, 'base64')) from bird.ws_prefs f where f.user_id = uid),
                    jsonb_build_object('rev', 0));

  elsif op = 'prefs_put' then
    v_base := coalesce((args->>'base_rev')::bigint, 0);
    select f.rev into v_rev from bird.ws_prefs f where f.user_id = uid for update;
    if coalesce(v_rev, 0) <> v_base then
      return jsonb_build_object('ok', false, 'code', 'conflict', 'rev', coalesce(v_rev, 0));
    end if;
    v_rev := nextval('bird.ws_rev');
    insert into bird.ws_prefs as f (user_id, rev, updated, key_id, body)
    values (uid, v_rev, (args->>'updated')::bigint, args->>'key_id', decode(args->>'body', 'base64'))
    on conflict (user_id) do update
      set rev = excluded.rev, updated = excluded.updated, key_id = excluded.key_id, body = excluded.body;
    return jsonb_build_object('ok', true, 'rev', v_rev);

  elsif op = 'export_page' then
    v_limit := least(100, greatest(1, coalesce((args->>'limit')::integer, 50)));
    select coalesce(jsonb_agg(jsonb_build_object('id', x.id, 'rev', x.rev, 'updated', x.updated, 'created', x.created,
             'n', x.n, 'att', x.att, 'pin', x.pin, 'arch', x.arch, 'key_id', x.key_id,
             'meta', encode(x.meta, 'base64'), 'body', encode(x.body, 'base64')) order by x.id), '[]'::jsonb)
      into v_items
      from (select * from bird.ws_convs w
             where w.user_id = uid and not w.deleted and w.id > coalesce(args->>'after', '')
             order by w.id limit v_limit) x;
    v_more := jsonb_array_length(v_items) = v_limit and exists (
      select 1 from bird.ws_convs w where w.user_id = uid and not w.deleted
         and w.id > (v_items->(v_limit - 1)->>'id'));
    return jsonb_build_object('items', v_items,
      'next', case when v_more then v_items->(v_limit - 1)->>'id' else null end,
      'consents', coalesce((select jsonb_agg(jsonb_build_object('kind', k.kind, 'value', k.value,
                    'version', k.version, 'at', k.at) order by k.at) from bird.consents k where k.user_id = uid),
                    '[]'::jsonb));

  elsif op = 'mem_get' then
    return (select jsonb_build_object(
      'items', coalesce((select jsonb_agg(jsonb_build_object('id', i.id, 'kind', i.kind, 'source', i.source,
                  'status', i.status, 'key_id', i.key_id, 'body', encode(i.body, 'base64'), 'updated', i.updated)
                  order by i.id) from bird.memory_items i where i.user_id = uid), '[]'::jsonb),
      'rev', m.rev, 'last_run', m.last_run, 'runs_day', m.runs_day, 'runs', m.runs, 'manual_day', m.manual_day,
      'paused', p.memory_paused)
      from bird.memory_state m where m.user_id = uid);

  elsif op in ('mem_set', 'mem_item_put', 'mem_item_delete') then
    if op = 'mem_set' then
      if jsonb_array_length(coalesce(args->'items', '[]'::jsonb)) > 20 then
        raise exception 'limit_memory';
      end if;
      delete from bird.memory_items i where i.user_id = uid;
      insert into bird.memory_items (user_id, id, kind, source, status, key_id, body)
      select uid, e->>'id', e->>'kind', e->>'source', e->>'status', e->>'key_id', decode(e->>'body', 'base64')
        from jsonb_array_elements(coalesce(args->'items', '[]'::jsonb)) e;
    elsif op = 'mem_item_put' then
      if not exists (select 1 from bird.memory_items i where i.user_id = uid and i.id = args->'item'->>'id')
         and (select count(*) from bird.memory_items i where i.user_id = uid) >= 20 then
        return jsonb_build_object('ok', false, 'code', 'limit_memory');
      end if;
      insert into bird.memory_items as i (user_id, id, kind, source, status, key_id, body, updated)
      values (uid, args->'item'->>'id', args->'item'->>'kind', args->'item'->>'source', args->'item'->>'status',
              args->'item'->>'key_id', decode(args->'item'->>'body', 'base64'), now())
      on conflict (user_id, id) do update
        set kind = excluded.kind, source = excluded.source, status = excluded.status, key_id = excluded.key_id,
            body = excluded.body, updated = now();
    else
      delete from bird.memory_items i where i.user_id = uid and i.id = args->>'id';
    end if;
    update bird.memory_state m
       set rev = m.rev + 1,
           last_run = case when coalesce((args->>'ran')::boolean, false) then now() else m.last_run end
     where m.user_id = uid
     returning m.rev into v_mrev;
    if args ? 'snapshot' then
      insert into bird.memory_snapshots (user_id, rev, key_id, body)
      values (uid, v_mrev, args->'snapshot'->>'key_id', decode(args->'snapshot'->>'body', 'base64'))
      on conflict (user_id, rev) do update set key_id = excluded.key_id, body = excluded.body;
      -- the person edited, paused or deleted a note: no older snapshot keeps it (a conversation pinned to one falls
      -- back to this one); the model's daily run keeps the last 3 (the prompt of an open conversation stays stable)
      delete from bird.memory_snapshots s
       where s.user_id = uid and (s.rev <= v_mrev - 3 or (op <> 'mem_set' and s.rev < v_mrev));
    end if;
    return jsonb_build_object('ok', true, 'rev', v_mrev);

  elsif op = 'mem_clear' then
    delete from bird.memory_items i where i.user_id = uid;
    delete from bird.memory_snapshots s where s.user_id = uid;
    update bird.memory_state m set rev = m.rev + 1 where m.user_id = uid returning m.rev into v_mrev;
    return jsonb_build_object('rev', v_mrev);

  elsif op = 'mem_pause' then
    update bird.profiles set memory_paused = coalesce((args->>'paused')::boolean, false) where id = uid
    returning * into p;
    return jsonb_build_object('paused', p.memory_paused);

  elsif op = 'mem_claim' then
    -- one run per person and per day, plus one asked by hand, within the day's cap for everyone (atomic)
    v_day := coalesce((args->>'day')::date, current_date);
    v_cap := coalesce((args->>'cap')::integer, 0);
    insert into bird.memory_runs_daily (day) values (v_day) on conflict (day) do nothing;
    select r.runs into v_runs from bird.memory_runs_daily r where r.day = v_day for update;
    if v_cap > 0 and v_runs >= v_cap then
      return jsonb_build_object('ok', false, 'reason', 'global');
    end if;
    if coalesce((args->>'manual')::boolean, false) then
      update bird.memory_state m set manual_day = v_day
       where m.user_id = uid and m.manual_day is distinct from v_day returning true into v_ok;
      if v_ok is null then
        return jsonb_build_object('ok', false, 'reason', 'manual');
      end if;
    else
      update bird.memory_state m set runs_day = v_day, runs = 1
       where m.user_id = uid and (m.runs_day is distinct from v_day or m.runs < 1) returning true into v_ok;
      if v_ok is null then
        return jsonb_build_object('ok', false, 'reason', 'daily');
      end if;
    end if;
    update bird.memory_runs_daily r set runs = r.runs + 1 where r.day = v_day;
    delete from bird.memory_runs_daily r where r.day < v_day - 60;
    return jsonb_build_object('ok', true);

  elsif op = 'mem_snapshot' then
    return coalesce(
      (select jsonb_build_object('rev', s.rev, 'key_id', s.key_id, 'body', encode(s.body, 'base64'))
         from bird.memory_snapshots s where s.user_id = uid and s.rev = (args->>'rev')::integer),
      (select jsonb_build_object('rev', s.rev, 'key_id', s.key_id, 'body', encode(s.body, 'base64'))
         from bird.memory_snapshots s where s.user_id = uid order by s.rev desc limit 1),
      jsonb_build_object('rev', 0));

  elsif op = 'rekey_page' then
    v_limit := least(500, greatest(1, coalesce((args->>'limit')::integer, 200)));
    select coalesce(jsonb_agg(r), '[]'::jsonb) into v_items from (
      select * from (
        select jsonb_build_object('table', 'conv', 'uid', w.user_id, 'id', w.id, 'rev', w.rev, 'key_id', w.key_id,
                                  'meta', encode(w.meta, 'base64'), 'body', encode(w.body, 'base64')) r
          from bird.ws_convs w where not w.deleted and w.key_id <> args->>'active'
        union all
        select jsonb_build_object('table', 'prefs', 'uid', f.user_id, 'id', 'prefs', 'rev', f.rev, 'key_id', f.key_id,
                                  'body', encode(f.body, 'base64'))
          from bird.ws_prefs f where f.key_id <> args->>'active'
        union all
        select jsonb_build_object('table', 'mem', 'uid', i.user_id, 'id', i.id, 'rev', 0, 'key_id', i.key_id,
                                  'body', encode(i.body, 'base64'))
          from bird.memory_items i where i.key_id <> args->>'active'
        union all
        select jsonb_build_object('table', 'snap', 'uid', s.user_id, 'id', s.rev::text, 'rev', s.rev,
                                  'key_id', s.key_id, 'body', encode(s.body, 'base64'))
          from bird.memory_snapshots s where s.key_id <> args->>'active'
      ) all_rows limit v_limit) t;
    return jsonb_build_object('items', v_items,
      'left', (select count(*) from bird.ws_convs w where not w.deleted and w.key_id <> args->>'active')
            + (select count(*) from bird.ws_prefs f where f.key_id <> args->>'active')
            + (select count(*) from bird.memory_items i where i.key_id <> args->>'active')
            + (select count(*) from bird.memory_snapshots s where s.key_id <> args->>'active'));

  elsif op = 'rekey_put' then
    -- compare-and-swap on the old key (and the revision of a conversation or the settings): the row is skipped when
    -- the person changed it meanwhile; the revision is NOT moved (the devices have nothing new to fetch)
    if args->>'table' = 'conv' then
      update bird.ws_convs w set key_id = args->>'key_id', meta = decode(args->>'meta', 'base64'),
             body = decode(args->>'body', 'base64')
       where w.user_id = (args->>'uid')::uuid and w.id = args->>'id' and w.key_id = args->>'old_key'
         and w.rev = (args->>'rev')::bigint returning true into v_ok;
    elsif args->>'table' = 'prefs' then
      update bird.ws_prefs f set key_id = args->>'key_id', body = decode(args->>'body', 'base64')
       where f.user_id = (args->>'uid')::uuid and f.key_id = args->>'old_key' and f.rev = (args->>'rev')::bigint
      returning true into v_ok;
    elsif args->>'table' = 'mem' then
      update bird.memory_items i set key_id = args->>'key_id', body = decode(args->>'body', 'base64')
       where i.user_id = (args->>'uid')::uuid and i.id = args->>'id' and i.key_id = args->>'old_key'
      returning true into v_ok;
    elsif args->>'table' = 'snap' then
      update bird.memory_snapshots s set key_id = args->>'key_id', body = decode(args->>'body', 'base64')
       where s.user_id = (args->>'uid')::uuid and s.rev = (args->>'id')::integer and s.key_id = args->>'old_key'
      returning true into v_ok;
    end if;
    return jsonb_build_object('ok', coalesce(v_ok, false));
  end if;

  raise exception 'bad_request';
end;
$$;

revoke all on function public.bird_workspace(text, uuid, jsonb) from public, anon, authenticated;
grant execute on function public.bird_workspace(text, uuid, jsonb) to service_role;

-- bird_forget (0006's version) plus the workspace: the synced conversations, settings, memory and consents go
-- first; the auth cascade removes them anyway if this step is missed.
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
revoke all on function public.bird_forget(uuid) from public, anon, authenticated;
grant execute on function public.bird_forget(uuid) to service_role;
