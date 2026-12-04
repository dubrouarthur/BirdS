-- Bird: « Projets » (docs/PROJECTS.md). A project groups conversations, the person's instructions for all of them and
-- a few files reused as context. For a person who chose the synced workspace (0008), each project follows them from
-- one device to another; without it, without an account, on Bird local's page or in secure mode, projects live in the
-- browser only and nothing reaches this database.
--
-- What is stored: one row per project, its id, a revision, the client's clock of its last change and a deleted flag
-- in clear; its body (name, emoji, colour, instructions, the text files' words, the other files' names and sizes)
-- SEALED by Bird's server (AES-256-GCM, BIRD_DATA_KEY, AAD bird-data|v1|uid|project|id): the database alone reveals
-- no name, no instruction, no file. PDFs and office files never come here: they stay on the device that added them.
-- Which conversation belongs to which project is sealed in the conversation's own ``meta`` (0008, with its title).
-- A deleted project leaves a tombstone without content for 90 days (so the other devices delete it too).
--
-- Same conventions as 0003/0004/0006/0007/0008: private schema `bird`, row level security ON and NO policy (anon and
-- authenticated can neither read nor write a row, even their own: only this server, with the secret key, through
-- the function below), one security-definer entry point with an empty search_path, executable by service_role only.
-- bytea crosses JSON as base64. Deleting the account cascades (auth.users) and bird_forget (redefined at the end,
-- 0009's version plus this table and 0012's share links) removes the rows first; « Effacer mes conversations
-- synchronisées » calls op `proj_wipe` here too. Key rotation: scripts/rekey_workspace.py re-seals these rows too (proj_rekey_*). Idempotent.

create schema if not exists bird;
create sequence if not exists bird.ws_rev;

create table if not exists bird.ws_projects (
  user_id uuid not null references auth.users (id) on delete cascade,
  id text not null check (id ~ '^p[A-Za-z0-9_-]{4,40}$'),
  rev bigint not null,
  deleted boolean not null default false,
  updated bigint not null,  -- the client's clock, ms (last write wins)
  key_id text check (key_id is null or key_id ~ '^[a-z0-9]{1,8}$'),
  body bytea check (body is null or octet_length(body) < 1000000),
  server_at timestamptz not null default now(),
  primary key (user_id, id),
  check (deleted or (key_id is not null and body is not null))
);
create index if not exists ws_projects_tomb on bird.ws_projects (server_at) where deleted;
create index if not exists ws_projects_key on bird.ws_projects (key_id);

alter table bird.ws_projects enable row level security;
revoke all on bird.ws_projects from public, anon, authenticated;

-- ops: list | get | put | delete | wipe | rekey_page | rekey_put (prefixed proj_ by the server: store.py)
--   proj_list   {}                                         -> {items: [{id, rev, deleted, updated, key_id, body}]}
--   proj_get    {id}                                       -> {item: {id, rev, deleted, updated, key_id, body} | null}
--   proj_put    {id, updated, key_id, body, max_projects}  -> {ok, rev} | {ok: false, code: conflict|quota, ...}
--   proj_delete {id, updated}                              -> {ok, rev} | {ok: false, code: conflict, ...}
--   proj_wipe   {}                                         -> {ok}
--   proj_rekey_page {active, limit} / proj_rekey_put {uid, id, rev, old_key, key_id, body}: across people, uid
--   ignored (scripts/rekey_workspace.py), compare-and-swap on the old key and the revision (which does not move)
create or replace function public.bird_projects(op text, uid uuid, args jsonb)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  r bird.ws_projects;
  v_rev bigint;
  v_updated bigint;
  v_live integer;
  v_id text;
  v_ok boolean;
begin
  args := coalesce(args, '{}'::jsonb);
  if op = 'proj_rekey_page' then
    v_live := least(500, greatest(1, coalesce((args->>'limit')::integer, 200)));
    return jsonb_build_object('items', coalesce((
      select jsonb_agg(jsonb_build_object('table', 'project', 'uid', t.user_id, 'id', t.id, 'rev', t.rev,
                                          'key_id', t.key_id, 'body', encode(t.body, 'base64')))
        from (select * from bird.ws_projects w where not w.deleted and w.key_id <> args->>'active'
              limit v_live) t), '[]'::jsonb),
      'left', (select count(*) from bird.ws_projects w where not w.deleted and w.key_id <> args->>'active'));
  elsif op = 'proj_rekey_put' then
    update bird.ws_projects w set key_id = args->>'key_id', body = decode(args->>'body', 'base64')
     where w.user_id = (args->>'uid')::uuid and w.id = args->>'id' and w.key_id = args->>'old_key'
       and w.rev = (args->>'rev')::bigint and not w.deleted
    returning true into v_ok;
    return jsonb_build_object('ok', coalesce(v_ok, false));
  end if;
  if uid is null or not exists (select 1 from auth.users u where u.id = uid) then
    raise exception 'not_found: user';
  end if;
  -- tombstones older than 90 days go (the other devices have had time to see them)
  delete from bird.ws_projects w where w.user_id = uid and w.deleted and w.server_at < now() - interval '90 days';

  if op = 'proj_list' then
    return jsonb_build_object('items', coalesce((
      select jsonb_agg(jsonb_build_object('id', w.id, 'rev', w.rev, 'deleted', w.deleted, 'updated', w.updated,
                                          'key_id', w.key_id, 'body', encode(w.body, 'base64')) order by w.rev)
        from bird.ws_projects w where w.user_id = uid), '[]'::jsonb));

  elsif op = 'proj_wipe' then
    delete from bird.ws_projects w where w.user_id = uid;
    return jsonb_build_object('ok', true);
  end if;

  v_id := args->>'id';
  if v_id is null or v_id !~ '^p[A-Za-z0-9_-]{4,40}$' then
    raise exception 'bad_request: id';
  end if;
  if op = 'proj_get' then
    return jsonb_build_object('item', (
      select jsonb_build_object('id', w.id, 'rev', w.rev, 'deleted', w.deleted, 'updated', w.updated,
                                'key_id', w.key_id, 'body', encode(w.body, 'base64'))
        from bird.ws_projects w where w.user_id = uid and w.id = v_id));
  end if;
  v_updated := coalesce((args->>'updated')::bigint, 0);
  select * into r from bird.ws_projects w where w.user_id = uid and w.id = v_id for update;
  if found and v_updated < r.updated then
    return jsonb_build_object('ok', false, 'code', 'conflict', 'rev', r.rev, 'updated', r.updated,
                              'deleted', r.deleted);
  end if;

  if op = 'proj_put' then
    if not found or r.deleted then
      -- one new project at a time per person: two devices creating the 100th at once never make it 101
      perform pg_advisory_xact_lock(hashtextextended('bird_projects:' || uid::text, 0));
      select count(*) into v_live from bird.ws_projects w where w.user_id = uid and not w.deleted;
      if v_live >= coalesce((args->>'max_projects')::integer, 100) then
        return jsonb_build_object('ok', false, 'code', 'quota', 'projects', v_live);
      end if;
    end if;
    v_rev := nextval('bird.ws_rev');
    insert into bird.ws_projects as w (user_id, id, rev, deleted, updated, key_id, body, server_at)
    values (uid, v_id, v_rev, false, v_updated, args->>'key_id', decode(args->>'body', 'base64'), now())
    on conflict (user_id, id) do update
      set rev = excluded.rev, deleted = false, updated = excluded.updated, key_id = excluded.key_id,
          body = excluded.body, server_at = now();
    return jsonb_build_object('ok', true, 'rev', v_rev);

  elsif op = 'proj_delete' then
    v_rev := nextval('bird.ws_rev');
    insert into bird.ws_projects as w (user_id, id, rev, deleted, updated, key_id, body, server_at)
    values (uid, v_id, v_rev, true, v_updated, null, null, now())
    on conflict (user_id, id) do update
      set rev = excluded.rev, deleted = true, updated = excluded.updated, key_id = null, body = null,
          server_at = now();
    return jsonb_build_object('ok', true, 'rev', v_rev);
  end if;

  raise exception 'bad_request';
end;
$$;

revoke all on function public.bird_projects(text, uuid, jsonb) from public, anon, authenticated;
grant execute on function public.bird_projects(text, uuid, jsonb) to service_role;

-- bird_forget (0009's version) plus « Projets » and « Lien de partage » (0012_share_links.sql, applied first): the
-- projects and the shared links go first; the auth cascade removes them anyway. Each guarded by to_regclass, so this
-- file also applies on a database where 0012 is not there yet.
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
  perform set_config('bird.forget', 'off', true);
  return jsonb_build_object('ok', true);
end;
$$;

revoke all on function public.bird_forget(uuid) from public, anon, authenticated;
grant execute on function public.bird_forget(uuid) to service_role;
