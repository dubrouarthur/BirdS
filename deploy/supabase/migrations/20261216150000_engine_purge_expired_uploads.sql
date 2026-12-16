-- The scheduled `purge` of the engine store (public.bird_engine_calls, migration 0026) now also removes the chat
-- documents sent by parts once their reference has expired, as the trigger of 20261216120000 does at each new
-- session and as MemoryCalls._purge does in tests. Without it, on a quiet night, an expired copy waited for the next
-- new session. A copy therefore leaves at least two minutes after its expiry, at the next activity of the store
-- (a new session or a purge); the 24-hour rule is unchanged for every row.
--
-- The function is the one of 0026, with the `purge` branch as its only difference. Same grants. Idempotent.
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
    delete from engine.sessions x
     where x.created_at < now() - interval '24 hours'
        or (x.owner like 'up-%' and x.exp < now() - interval '2 minutes');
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
