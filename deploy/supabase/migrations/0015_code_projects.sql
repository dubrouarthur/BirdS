-- Bird: code projects kept in Bird's Supabase (birds/web/codegit_store.py, docs/CODE_PROJECTS.md § Stockage).
--
-- On a serverless host (Vercel) there is no lasting disk and several instances answer at once: each code project
-- (a git repository) lives here instead, so every instance sees the same project and nothing is lost when one goes.
--
-- What is stored, per project:
--   - a row in bird.code_projects: its id (40 hex: an HMAC of the browser's capability under the server's secret, never
--     the capability itself), its owner (« user:<uuid> » for a signed-in person, « anon:<16 hex> » for a visitor: an
--     HMAC of the network, used for the quotas only), a VERSION that moves by one at each write (compare-and-swap: two
--     instances writing at once, one wins and the other reloads and replays its commits on top; nothing is lost),
--     the head commit, the archive's size, its storage path and key id, dates (created, updated, used);
--   - the repository itself, one object in the PRIVATE Storage bucket `code-projects`: a tar of the bare repository,
--     SEALED by Bird's server (AES-256-GCM, BIRD_DATA_KEY, kept out of this database, associated data = owner, id and
--     version): the database and the bucket alone reveal no file, no name and no commit message.
-- A project untouched for BIRD_CODE_TTL_DAYS (the server passes it) is deleted by op `expired`, which returns the
-- storage paths for the server to remove. Deleting an account sets user_id to null: the project is refused at once
-- and op `expired` removes it with its archive.
--
-- Same conventions as 0003/0008/0012/0013: private schema `bird`, row level security ON and NO policy (anon and
-- authenticated can neither read nor write a row), one security-definer entry point with an empty search_path,
-- executable by service_role only. The bucket is private, and a RESTRICTIVE policy keeps anon and authenticated out
-- of it even if a broader policy is added on storage.objects one day. Idempotent. Never applied by the code itself.

create schema if not exists bird;

create table if not exists bird.code_projects (
  id text primary key check (id ~ '^[0-9a-f]{40}$'),
  owner text not null check (owner ~ '^(user:[0-9a-f-]{36}|anon:[0-9a-f]{16})$'),
  user_id uuid references auth.users (id) on delete set null,  -- for « user: » owners: the account's deletion
  version bigint not null default 0 check (version >= 0),
  head text check (head is null or head ~ '^[0-9a-f]{40}$'),
  path text check (path is null or path ~ '^[0-9a-f]{40}/[0-9]{1,12}-[0-9a-f]{8,32}\.bin$'),
  key_id text check (key_id is null or key_id ~ '^[a-z0-9]{1,8}$'),
  size bigint not null default 0 check (size >= 0),
  created timestamptz not null default now(),
  updated timestamptz not null default now(),
  used timestamptz not null default now(),
  check ((version = 0) = (path is null))
);
create index if not exists code_projects_owner on bird.code_projects (owner);
create index if not exists code_projects_used on bird.code_projects (used);

alter table bird.code_projects enable row level security;
revoke all on bird.code_projects from public, anon, authenticated;

-- ops (args jsonb):
--   get     {id}                                             -> {ok, id, owner, version, head, path, key_id, size}
--                                                               | {ok: false, code: not_found}   (touches `used`)
--   create  {id, owner, max_projects}                        -> {ok, version: 0} | {ok: false, code: quota|exists}
--   commit  {id, version, path, key_id, head, size, max_project_bytes, max_owner_bytes}
--                                                            -> {ok, version, old_path}
--                                                               | {ok: false, code: conflict|not_found|too_large|quota,
--                                                                  version}
--   delete  {id}                                             -> {ok, path}
--   expired {days, limit}                                    -> {ok, paths: [...]}  (rows deleted; the server removes
--                                                               the archives). Also: an account deleted, a creation
--                                                               never written (version 0 for more than a day).
--   usage   {owner}                                          -> {ok, projects, bytes}
create or replace function public.bird_code(op text, args jsonb)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  r bird.code_projects;
  v_n integer;
  v_bytes bigint;
  v_paths jsonb;
  v_uid uuid;
begin
  args := coalesce(args, '{}'::jsonb);
  if op not in ('get', 'create', 'commit', 'delete', 'expired', 'usage') then
    raise exception 'bad_request';
  end if;

  if op = 'get' then
    select * into r from bird.code_projects where id = args->>'id';
    if not found or (r.owner like 'user:%' and r.user_id is null) then
      return jsonb_build_object('ok', false, 'code', 'not_found');
    end if;
    if r.used < now() - interval '1 hour' then
      update bird.code_projects set used = now() where id = r.id;
    end if;
    return jsonb_build_object('ok', true, 'id', r.id, 'owner', r.owner, 'version', r.version, 'head', r.head,
      'path', r.path, 'key_id', r.key_id, 'size', r.size);
  end if;

  if op = 'create' then
    if args->>'owner' like 'user:%' then
      v_uid := substr(args->>'owner', 6)::uuid;
      if not exists (select 1 from auth.users where id = v_uid) then
        return jsonb_build_object('ok', false, 'code', 'not_found');
      end if;
    end if;
    -- one creation at a time per owner: the count below cannot be passed by two instances at once
    perform pg_advisory_xact_lock(hashtext('bird_code:' || (args->>'owner')));
    select count(*) into v_n from bird.code_projects where owner = args->>'owner';
    if v_n >= coalesce((args->>'max_projects')::integer, 50) then
      return jsonb_build_object('ok', false, 'code', 'quota');
    end if;
    insert into bird.code_projects (id, owner, user_id) values (args->>'id', args->>'owner', v_uid)
    on conflict (id) do nothing;
    get diagnostics v_n = row_count;
    if v_n = 0 then
      return jsonb_build_object('ok', false, 'code', 'exists');
    end if;
    return jsonb_build_object('ok', true, 'version', 0);
  end if;

  if op = 'commit' then
    select * into r from bird.code_projects where id = args->>'id' for update;
    if not found or (r.owner like 'user:%' and r.user_id is null) then
      return jsonb_build_object('ok', false, 'code', 'not_found');
    end if;
    if r.version <> (args->>'version')::bigint then
      return jsonb_build_object('ok', false, 'code', 'conflict', 'version', r.version);
    end if;
    if (args->>'size')::bigint > coalesce((args->>'max_project_bytes')::bigint, 45000000) then
      return jsonb_build_object('ok', false, 'code', 'too_large', 'version', r.version);
    end if;
    select coalesce(sum(size), 0) into v_bytes from bird.code_projects where owner = r.owner and id <> r.id;
    if v_bytes + (args->>'size')::bigint > coalesce((args->>'max_owner_bytes')::bigint, 200000000) then
      return jsonb_build_object('ok', false, 'code', 'quota', 'version', r.version);
    end if;
    update bird.code_projects
      set version = r.version + 1, path = args->>'path', key_id = args->>'key_id', head = nullif(args->>'head', ''),
          size = (args->>'size')::bigint, updated = now(), used = now()
      where id = r.id;
    return jsonb_build_object('ok', true, 'version', r.version + 1, 'old_path', r.path);
  end if;

  if op = 'delete' then
    delete from bird.code_projects where id = args->>'id' returning * into r;
    return jsonb_build_object('ok', found, 'path', r.path);
  end if;

  if op = 'usage' then
    select count(*), coalesce(sum(size), 0) into v_n, v_bytes from bird.code_projects where owner = args->>'owner';
    return jsonb_build_object('ok', true, 'projects', v_n, 'bytes', v_bytes);
  end if;

  -- expired
  with gone as (
    delete from bird.code_projects where id in (
      select id from bird.code_projects
      where used < now() - make_interval(days => greatest(1, coalesce((args->>'days')::integer, 30)))
         or (owner like 'user:%' and user_id is null)
         or (version = 0 and created < now() - interval '1 day')
      limit least(1000, greatest(1, coalesce((args->>'limit')::integer, 200))))
    returning path)
  select coalesce(jsonb_agg(path) filter (where path is not null), '[]'::jsonb) into v_paths from gone;
  return jsonb_build_object('ok', true, 'paths', v_paths);
end;
$$;
revoke all on function public.bird_code(text, jsonb) from public, anon, authenticated;
grant execute on function public.bird_code(text, jsonb) to service_role;

-- The private bucket of the archives (50 MB at most each: Supabase's own upload limit on the free plan).
insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values ('code-projects', 'code-projects', false, 52428800, array['application/octet-stream'])
on conflict (id) do update set public = false, file_size_limit = excluded.file_size_limit,
  allowed_mime_types = excluded.allowed_mime_types;

-- No permissive policy is given on this bucket: only service_role (which bypasses row level security) reaches it.
-- This RESTRICTIVE policy is ANDed with any other policy of storage.objects, so a broad policy added later for
-- another bucket can never open this one to a browser.
drop policy if exists "bird code projects: server only" on storage.objects;
create policy "bird code projects: server only" on storage.objects
  as restrictive for all to anon, authenticated
  using (bucket_id <> 'code-projects')
  with check (bucket_id <> 'code-projects');
