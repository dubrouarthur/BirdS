-- Bird AI Studio, « Partager une version d'essai » (birds/web/studio/poc_share.py, poc_store.py, docs/
-- STUDIO_WORKFLOWS.md § 12-13): a signed-in person shares a use case's mini-version (POC) by a link; anyone with the
-- link can try it, within the owner's daily budget.
--
-- What is stored, per link:
--   - its id (22 characters of a 128-bit random value), its owner, the use case it belongs to, the agent's version,
--     dates (made, expires: 7, 30 or 90 days, never « forever »), counters (views, runs, thumbs) and the daily cap of
--     runs (the owner's budget: 20 by default, 200 at most), in clear;
--   - the snapshot (the agent rebuilt by an allowlist on the server: never a token, a connector, an unticked source),
--     the ticked documents' passages and the title, SEALED by Bird's server (AES-256-GCM, BIRD_DATA_KEY, out of this
--     database; the associated data binds the owner, the kind and the link's id): the database alone reveals nothing.
-- Revoking WIPES the sealed content at once and keeps the id with revoked_at (the page says « retirée », 410); an
-- expired link's content is wiped the first time it is asked for. Runs: counted atomically per link and day, and per
-- visitor and day (5; the visitor is a daily HMAC of the address computed by the server, never the address);
-- a visitor's comment is sealed. Deleting the account cascades (auth.users).
--
-- Also REDEFINES public.bird_forget: 0013's version plus studio.use_cases / studio.eval_runs (0024) and
-- bird.poc_links (here), each guarded by to_regclass. Apply after 0013 and 0024.
--
-- Same conventions as 0012: private schema `bird`, row level security ON and no policy, `revoke all` for the client
-- roles, one security-definer entry point with an empty search_path, executable by service_role only. Idempotent.
create schema if not exists bird;

create table if not exists bird.poc_links (
  id text primary key check (id ~ '^[A-Za-z0-9_-]{22}$'),
  owner uuid not null references auth.users (id) on delete cascade,
  case_id text check (case_id is null or case_id ~ '^uc-[a-z0-9]{8,24}$'),
  agent_version integer not null default 0 check (agent_version >= 0),
  key_id text not null check (key_id ~ '^[a-z0-9]{1,8}$'),
  snapshot_sealed bytea check (snapshot_sealed is null or octet_length(snapshot_sealed) < 1500000),
  docs_sealed bytea check (docs_sealed is null or octet_length(docs_sealed) < 4000000),
  title_sealed bytea check (title_sealed is null or octet_length(title_sealed) < 4096),
  expires_at timestamptz not null,
  max_runs_per_day integer not null default 20 check (max_runs_per_day between 1 and 200),
  views integer not null default 0,
  runs_total integer not null default 0,
  up integer not null default 0,
  down integer not null default 0,
  revoked_at timestamptz,
  created_at timestamptz not null default now()
);
create index if not exists poc_links_owner on bird.poc_links (owner, created_at desc);

create table if not exists bird.poc_daily (
  link_id text not null references bird.poc_links (id) on delete cascade,
  day date not null,
  runs integer not null default 0,
  primary key (link_id, day)
);

create table if not exists bird.poc_visitors (
  link_id text not null references bird.poc_links (id) on delete cascade,
  day date not null,
  visitor text not null check (visitor ~ '^[0-9a-f]{16,64}$'),
  runs integer not null default 0,
  primary key (link_id, day, visitor)
);

create table if not exists bird.poc_feedback (
  id bigserial primary key,
  link_id text not null references bird.poc_links (id) on delete cascade,
  thumb text not null check (thumb in ('up', 'down')),
  key_id text check (key_id is null or key_id ~ '^[a-z0-9]{1,8}$'),
  comment_sealed bytea check (comment_sealed is null or octet_length(comment_sealed) < 4096),
  created_at timestamptz not null default now()
);
create index if not exists poc_feedback_link on bird.poc_feedback (link_id, created_at desc);

alter table bird.poc_links enable row level security;
alter table bird.poc_daily enable row level security;
alter table bird.poc_visitors enable row level security;
alter table bird.poc_feedback enable row level security;
revoke all on bird.poc_links from public, anon, authenticated;
revoke all on bird.poc_daily from public, anon, authenticated;
revoke all on bird.poc_visitors from public, anon, authenticated;
revoke all on bird.poc_feedback from public, anon, authenticated;
revoke all on sequence bird.poc_feedback_id_seq from public, anon, authenticated;

-- ops (owner: the account the server authenticated; null for the visitor's calls get, count_run, feedback, and kill):
--   create        {id, case_id, agent_version, key_id, snapshot, docs, meta, days, max_day} -> {ok, created, expires}
--                 | {ok: false, code: limit_live (10 active) | limit_hour (5 an hour)}
--   list          {case_id?}            -> {items: [{id, case_id, key_id, meta, created, expires, max_day, views,
--                                           runs_total, runs_today, revoked_at, up, down, state}]}
--   get           {id, count}           -> {ok, owner, key_id, snapshot, docs, meta, created, expires, max_day, ...}
--                                          | {ok: false, code: not_found | gone | expired}
--   count_run     {id, visitor}         -> {ok, left} | {ok: false, code: limit_day | limit_visitor | gone | expired}
--   feedback      {id, thumb, key_id?, comment?} -> {ok}
--   feedback_list {id}                  -> {items: [{thumb, key_id, comment, at}]}
--   revoke {id} | revoke_case {case_id} | kill {id} | wipe {}
create or replace function public.bird_poc_links(op text, owner uuid, args jsonb)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  r bird.poc_links;
  v_day date := (now() at time zone 'utc')::date;
  v_n integer;
  v_runs integer;
  v_mine integer;
  v_days integer;
begin
  args := coalesce(args, '{}'::jsonb);
  if op not in ('create', 'list', 'get', 'count_run', 'revoke', 'revoke_case', 'kill', 'feedback', 'feedback_list',
                'wipe') then
    raise exception 'bad_request';
  end if;

  if op in ('get', 'count_run', 'feedback') then
    select * into r from bird.poc_links l where l.id = args->>'id' for update;
    if not found then
      return jsonb_build_object('ok', false, 'code', 'not_found');
    end if;
    if r.revoked_at is not null then
      return jsonb_build_object('ok', false, 'code', 'gone');
    end if;
    if r.expires_at <= now() then
      update bird.poc_links l set snapshot_sealed = null, docs_sealed = null, title_sealed = null where l.id = r.id;
      delete from bird.poc_feedback f where f.link_id = r.id;
      return jsonb_build_object('ok', false, 'code', 'expired');
    end if;
    if op = 'get' then
      if coalesce((args->>'count')::boolean, false) then
        update bird.poc_links l set views = l.views + 1 where l.id = r.id;
      end if;
      return jsonb_build_object('ok', true, 'owner', r.owner, 'key_id', r.key_id,
        'snapshot', encode(r.snapshot_sealed, 'base64'), 'docs', encode(r.docs_sealed, 'base64'),
        'meta', encode(r.title_sealed, 'base64'), 'created', extract(epoch from r.created_at),
        'expires', extract(epoch from r.expires_at), 'max_day', r.max_runs_per_day, 'agent_version', r.agent_version,
        'case_id', r.case_id);
    end if;
    if op = 'count_run' then
      -- atomic: the link's row is locked, the day's and the visitor's counters checked and counted in one step
      insert into bird.poc_daily (link_id, day, runs) values (r.id, v_day, 0) on conflict do nothing;
      select d.runs into v_runs from bird.poc_daily d where d.link_id = r.id and d.day = v_day for update;
      if v_runs >= r.max_runs_per_day then
        return jsonb_build_object('ok', false, 'code', 'limit_day');
      end if;
      if coalesce(args->>'visitor', '') !~ '^[0-9a-f]{16,64}$' then
        raise exception 'bad_request';
      end if;
      insert into bird.poc_visitors (link_id, day, visitor, runs) values (r.id, v_day, args->>'visitor', 0)
        on conflict do nothing;
      select v.runs into v_mine from bird.poc_visitors v
       where v.link_id = r.id and v.day = v_day and v.visitor = args->>'visitor' for update;
      if v_mine >= 5 then
        return jsonb_build_object('ok', false, 'code', 'limit_visitor');
      end if;
      update bird.poc_daily d set runs = d.runs + 1 where d.link_id = r.id and d.day = v_day;
      update bird.poc_visitors v set runs = v.runs + 1
       where v.link_id = r.id and v.day = v_day and v.visitor = args->>'visitor';
      update bird.poc_links l set runs_total = l.runs_total + 1 where l.id = r.id;
      delete from bird.poc_daily d where d.link_id = r.id and d.day < v_day - 7;
      delete from bird.poc_visitors v where v.link_id = r.id and v.day < v_day;
      return jsonb_build_object('ok', true, 'left', least(r.max_runs_per_day - v_runs - 1, 5 - v_mine - 1));
    end if;
    -- feedback
    if args->>'thumb' not in ('up', 'down') then
      raise exception 'bad_request';
    end if;
    insert into bird.poc_feedback (link_id, thumb, key_id, comment_sealed)
    values (r.id, args->>'thumb', nullif(args->>'key_id', ''),
            case when args->>'comment' is null then null else decode(args->>'comment', 'base64') end);
    if args->>'thumb' = 'up' then
      update bird.poc_links l set up = l.up + 1 where l.id = r.id;
    else
      update bird.poc_links l set down = l.down + 1 where l.id = r.id;
    end if;
    delete from bird.poc_feedback f where f.link_id = r.id and f.id not in
      (select x.id from bird.poc_feedback x where x.link_id = r.id order by x.created_at desc, x.id desc limit 200);
    return jsonb_build_object('ok', true);
  end if;

  if op = 'kill' then  -- the service's owner removes a reported link (the server checks the admin account first)
    update bird.poc_links l set snapshot_sealed = null, docs_sealed = null, title_sealed = null,
           revoked_at = coalesce(l.revoked_at, now()) where l.id = args->>'id';
    get diagnostics v_n = row_count;
    delete from bird.poc_feedback f where f.link_id = args->>'id';
    return jsonb_build_object('ok', v_n > 0);
  end if;

  if owner is null then
    raise exception 'bad_request';
  end if;
  -- every call of a person wipes the content of that person's expired links (their ids stay: 410, not 404)
  update bird.poc_links l set snapshot_sealed = null, docs_sealed = null, title_sealed = null
   where l.owner = bird_poc_links.owner and l.expires_at <= now() and l.snapshot_sealed is not null;

  if op = 'create' then
    if coalesce(args->>'id', '') !~ '^[A-Za-z0-9_-]{22}$' then
      raise exception 'bad_request';
    end if;
    select count(*) into v_n from bird.poc_links l
     where l.owner = bird_poc_links.owner and l.revoked_at is null and l.expires_at > now();
    if v_n >= 10 then
      return jsonb_build_object('ok', false, 'code', 'limit_live');
    end if;
    select count(*) into v_n from bird.poc_links l
     where l.owner = bird_poc_links.owner and l.created_at > now() - interval '1 hour';
    if v_n >= 5 then
      return jsonb_build_object('ok', false, 'code', 'limit_hour');
    end if;
    v_days := coalesce((args->>'days')::integer, 30);
    if v_days not in (7, 30, 90) then
      v_days := 30;
    end if;
    insert into bird.poc_links (id, owner, case_id, agent_version, key_id, snapshot_sealed, docs_sealed, title_sealed,
                                expires_at, max_runs_per_day)
    values (args->>'id', bird_poc_links.owner, nullif(args->>'case_id', ''), coalesce((args->>'agent_version')::integer, 0),
            args->>'key_id', decode(args->>'snapshot', 'base64'),
            case when args->>'docs' is null then null else decode(args->>'docs', 'base64') end,
            decode(args->>'meta', 'base64'), now() + make_interval(days => v_days),
            least(200, greatest(1, coalesce((args->>'max_day')::integer, 20))))
    returning * into r;
    return jsonb_build_object('ok', true, 'created', extract(epoch from r.created_at),
                              'expires', extract(epoch from r.expires_at));
  end if;

  if op = 'list' then
    return jsonb_build_object('items', coalesce((
      select jsonb_agg(jsonb_build_object('id', l.id, 'case_id', l.case_id, 'key_id', l.key_id,
               'meta', encode(l.title_sealed, 'base64'), 'created', extract(epoch from l.created_at),
               'expires', extract(epoch from l.expires_at), 'max_day', l.max_runs_per_day, 'views', l.views,
               'runs_total', l.runs_total, 'up', l.up, 'down', l.down,
               'revoked_at', extract(epoch from l.revoked_at),
               'runs_today', coalesce((select d.runs from bird.poc_daily d where d.link_id = l.id and d.day = v_day), 0),
               'state', case when l.revoked_at is not null then 'gone' when l.expires_at <= now() then 'expired'
                             else 'live' end) order by l.created_at desc)
        from (select * from bird.poc_links x where x.owner = bird_poc_links.owner
                and (args->>'case_id' is null or x.case_id = args->>'case_id')
              order by x.created_at desc limit 100) l), '[]'::jsonb));
  end if;

  if op = 'feedback_list' then
    perform 1 from bird.poc_links l where l.id = args->>'id' and l.owner = bird_poc_links.owner;
    if not found then
      raise exception 'not_found';
    end if;
    return jsonb_build_object('items', coalesce((
      select jsonb_agg(jsonb_build_object('thumb', f.thumb, 'key_id', f.key_id,
               'comment', encode(f.comment_sealed, 'base64'), 'at', extract(epoch from f.created_at))
             order by f.created_at desc)
        from bird.poc_feedback f where f.link_id = args->>'id'), '[]'::jsonb));
  end if;

  if op = 'revoke' then
    update bird.poc_links l set snapshot_sealed = null, docs_sealed = null, title_sealed = null,
           revoked_at = coalesce(l.revoked_at, now())
     where l.id = args->>'id' and l.owner = bird_poc_links.owner;
    get diagnostics v_n = row_count;
    if v_n = 0 then
      raise exception 'not_found';
    end if;
    delete from bird.poc_feedback f where f.link_id = args->>'id';
    return jsonb_build_object('ok', true);
  end if;

  if op = 'revoke_case' then
    update bird.poc_links l set snapshot_sealed = null, docs_sealed = null, title_sealed = null, revoked_at = now()
     where l.owner = bird_poc_links.owner and l.case_id = args->>'case_id' and l.revoked_at is null;
    get diagnostics v_n = row_count;
    delete from bird.poc_feedback f using bird.poc_links l
     where f.link_id = l.id and l.owner = bird_poc_links.owner and l.case_id = args->>'case_id';
    return jsonb_build_object('ok', true, 'n', v_n);
  end if;

  -- wipe
  delete from bird.poc_links l where l.owner = bird_poc_links.owner;
  return jsonb_build_object('ok', true);
end;
$$;

revoke all on function public.bird_poc_links(text, uuid, jsonb) from public, anon, authenticated;
grant execute on function public.bird_poc_links(text, uuid, jsonb) to service_role;

-- bird_forget (0013's version) plus the use cases and their runs (0024) and the trial links (here): they go first;
-- the auth cascade removes them anyway. Each guarded by to_regclass, so this file also applies without 0024.
create or replace function public.bird_forget(uid uuid)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
begin
  perform set_config('bird.forget', 'on', true);
  if to_regclass('bird.ws_projects') is not null then
    execute 'delete from bird.ws_projects where user_id = $1' using uid;
  end if;
  if to_regclass('bird.share_links') is not null then
    execute 'delete from bird.share_links where user_id = $1' using uid;
    execute 'delete from bird.share_daily where user_id = $1' using uid;
  end if;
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
  if to_regclass('studio.use_cases') is not null then
    execute 'delete from studio.eval_runs where owner = $1' using uid;
    execute 'delete from studio.use_cases where owner = $1' using uid;
  end if;
  if to_regclass('bird.poc_links') is not null then
    execute 'delete from bird.poc_links where owner = $1' using uid;
  end if;
  perform set_config('bird.forget', 'off', true);
  return jsonb_build_object('ok', true);
end;
$$;

revoke all on function public.bird_forget(uuid) from public, anon, authenticated;
grant execute on function public.bird_forget(uuid) to service_role;
