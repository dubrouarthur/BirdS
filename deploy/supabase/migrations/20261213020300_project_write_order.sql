-- Synchronize first writes in the existing projects RPC (0013_projects.sql).
-- FOR UPDATE cannot lock a project that doesn't exist yet. Wait for this account's
-- preceding writer before checking the timestamp and quota, even for a deletion.
-- Project reads and other accounts do not take this account's advisory lock.
-- No changes to stored content, revision numbers, grants or the rekey protocol.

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
  -- Serialize mutations per account before looking up a possibly absent project.
  if op in ('proj_put', 'proj_delete', 'proj_wipe') then
    perform pg_advisory_xact_lock(hashtextextended('bird_projects:' || uid::text, 0));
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
