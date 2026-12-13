-- Studio publications must compare and write in one transaction. Callers use
-- *_checked with a mandatory expected_version: the previous RPC rejects those
-- operation names instead of silently ignoring an optimistic concurrency check.
-- Keep the original operations for older clients. All other 0003 paths and
-- service_role rights are unchanged. No table data is rewritten.
create or replace function public.bird_studio(op text, owner uuid, args jsonb)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_id text;
  v_spec jsonb;
  v_version integer;
  v_old jsonb;
  v_out jsonb;
  v_sealed text;
begin
  if bird_studio.owner is null or not exists (select 1 from auth.users u where u.id = bird_studio.owner) then
    raise exception 'not_found: owner';
  end if;
  args := coalesce(args, '{}'::jsonb);

  if op in ('agent_save_checked', 'agent_delete_checked', 'agent_restore_checked') then
    if args->>'expected_version' is null then
      raise exception 'bad_request';
    end if;
    op := regexp_replace(op, '_checked$', '');
  end if;

  if op in ('agent_save', 'agent_delete', 'agent_restore') then
    -- A row lock alone cannot order concurrent first publications or enforce
    -- the per-account agent limit. This also covers the read inside restore.
    perform pg_advisory_xact_lock(hashtextextended('bird_studio:' || bird_studio.owner::text, 0));
    v_id := case when op = 'agent_save' then args->'agent'->>'id' else args->>'id' end;
    if args->>'expected_version' is not null then
      if jsonb_typeof(args->'expected_version') <> 'number' or args->>'expected_version' !~ '^[0-9]+$' then
        raise exception 'bad_request';
      end if;
      select a.version into v_version from studio.agents a
        where a.owner = bird_studio.owner and a.id = v_id;
      -- Version zero denotes absence, including a deletion on another device.
      v_version := coalesce(v_version, 0);
      if to_jsonb(v_version) <> args->'expected_version' then
        return jsonb_build_object('ok', false, 'code', 'version_conflict', 'version', v_version);
      end if;
    end if;
  end if;

  if op = 'library' then
    return jsonb_build_object(
      'agents', coalesce((select jsonb_agg(a.spec || jsonb_build_object('version', a.version,
                 'updated_at', extract(epoch from a.updated_at)) order by a.updated_at desc)
                 from studio.agents a where a.owner = bird_studio.owner), '[]'::jsonb),
      'skills', coalesce((select jsonb_agg(jsonb_build_object('id', s.id, 'name', s.name,
                 'description', s.description, 'body', s.body, 'license', s.license,
                 'updated_at', extract(epoch from s.updated_at)) order by s.name)
                 from studio.skills s where s.owner = bird_studio.owner), '[]'::jsonb),
      'servers', coalesce((select jsonb_agg(jsonb_build_object('id', m.id, 'label', m.label, 'url', m.url,
                 'auth', jsonb_strip_nulls(jsonb_build_object('kind', m.auth_kind, 'header', m.auth_header)),
                 'tools', m.tools, 'has_secret', m.token_sealed is not null) order by m.label)
                 from studio.mcp_servers m where m.owner = bird_studio.owner), '[]'::jsonb));

  elsif op = 'agent_save' then
    v_spec := args->'agent';
    if v_id is null or jsonb_typeof(v_spec) <> 'object' then
      raise exception 'bad_request';
    end if;
    if not exists (select 1 from studio.agents a where a.owner = bird_studio.owner and a.id = v_id)
       and (select count(*) from studio.agents a where a.owner = bird_studio.owner) >= 50 then
      raise exception 'limit_agents';
    end if;
    insert into studio.agents as a (owner, id, spec) values (bird_studio.owner, v_id, v_spec)
    on conflict on constraint agents_pkey do update
      set spec = excluded.spec, version = a.version + 1, updated_at = now()
    returning a.version into v_version;
    insert into studio.agent_versions (owner, agent_id, version, spec)
    values (bird_studio.owner, v_id, v_version, v_spec);
    delete from studio.agent_versions v
     where v.owner = bird_studio.owner and v.agent_id = v_id and v.version <= v_version - 30;
    delete from studio.agent_skills x where x.owner = bird_studio.owner and x.agent_id = v_id;
    insert into studio.agent_skills (owner, agent_id, skill_id)
    select bird_studio.owner, v_id, s.id from studio.skills s
     where s.owner = bird_studio.owner
       and s.id in (select jsonb_array_elements_text(coalesce(v_spec->'skills', '[]'::jsonb)));
    return jsonb_build_object('version', v_version, 'updated_at', extract(epoch from now()));

  elsif op = 'agent_delete' then
    delete from studio.agents a where a.owner = bird_studio.owner and a.id = args->>'id';
    return jsonb_build_object('ok', true);

  elsif op = 'agent_versions' then
    if not exists (select 1 from studio.agents a where a.owner = bird_studio.owner and a.id = args->>'id') then
      raise exception 'not_found';
    end if;
    return jsonb_build_object('versions', coalesce((select jsonb_agg(jsonb_build_object('version', v.version,
      'created_at', extract(epoch from v.created_at), 'name', v.spec->>'name') order by v.version desc)
      from studio.agent_versions v where v.owner = bird_studio.owner and v.agent_id = args->>'id'), '[]'::jsonb));

  elsif op = 'agent_restore' then
    select v.spec into v_old from studio.agent_versions v
     where v.owner = bird_studio.owner and v.agent_id = args->>'id' and v.version = (args->>'version')::integer;
    if v_old is null then
      raise exception 'not_found';
    end if;
    v_out := public.bird_studio('agent_save', bird_studio.owner, jsonb_build_object('agent', v_old));
    return v_out || jsonb_build_object('agent', v_old);

  elsif op = 'skill_save' then
    v_spec := args->'skill';
    v_id := v_spec->>'id';
    if v_id is null then
      raise exception 'bad_request';
    end if;
    if not exists (select 1 from studio.skills s where s.owner = bird_studio.owner and s.id = v_id)
       and (select count(*) from studio.skills s where s.owner = bird_studio.owner) >= 100 then
      raise exception 'limit_skills';
    end if;
    insert into studio.skills as s (owner, id, name, description, body, license)
    values (bird_studio.owner, v_id, v_spec->>'name', v_spec->>'description', v_spec->>'body', v_spec->>'license')
    on conflict on constraint skills_pkey do update
      set name = excluded.name, description = excluded.description, body = excluded.body,
          license = excluded.license, updated_at = now();
    return jsonb_build_object('ok', true);

  elsif op = 'skill_delete' then
    delete from studio.skills s where s.owner = bird_studio.owner and s.id = args->>'id';
    return jsonb_build_object('ok', true);

  elsif op = 'server_save' then
    v_spec := args->'server';
    v_id := v_spec->>'id';
    if v_id is null then
      raise exception 'bad_request';
    end if;
    if not exists (select 1 from studio.mcp_servers m where m.owner = bird_studio.owner and m.id = v_id)
       and (select count(*) from studio.mcp_servers m where m.owner = bird_studio.owner) >= 20 then
      raise exception 'limit_servers';
    end if;
    if coalesce((args->>'keep_secret')::boolean, false) then
      select m.token_sealed into v_sealed from studio.mcp_servers m where m.owner = bird_studio.owner and m.id = v_id;
    else
      v_sealed := args->>'token_sealed';
    end if;
    insert into studio.mcp_servers as m (owner, id, label, url, auth_kind, auth_header, token_sealed, tools)
    values (bird_studio.owner, v_id, v_spec->>'label', v_spec->>'url', coalesce(v_spec->'auth'->>'kind', 'none'),
            v_spec->'auth'->>'header', v_sealed, coalesce(v_spec->'tools', '[]'::jsonb))
    on conflict on constraint mcp_servers_pkey do update
      set label = excluded.label, url = excluded.url, auth_kind = excluded.auth_kind,
          auth_header = excluded.auth_header, token_sealed = excluded.token_sealed, tools = excluded.tools,
          updated_at = now();
    return jsonb_build_object('ok', true, 'has_secret', v_sealed is not null);

  elsif op = 'server_delete' then
    delete from studio.mcp_servers m where m.owner = bird_studio.owner and m.id = args->>'id';
    return jsonb_build_object('ok', true);

  elsif op = 'server_secrets' then
    return jsonb_build_object('secrets', coalesce((select jsonb_object_agg(m.id, m.token_sealed)
      from studio.mcp_servers m where m.owner = bird_studio.owner and m.token_sealed is not null
       and m.id in (select jsonb_array_elements_text(coalesce(args->'ids', '[]'::jsonb)))), '{}'::jsonb));
  end if;
  raise exception 'bad_request';
end;
$$;

revoke all on function public.bird_studio(text, uuid, jsonb) from public, anon, authenticated;
grant execute on function public.bird_studio(text, uuid, jsonb) to service_role;
