-- Atomic browser-to-account Studio import. Extends 20261213033000 without
-- changing stored rows or adding access to the private schema. Apply before the API.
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
  v_agent_ids text[] := '{}';
  v_skill_ids text[] := '{}';
  v_needed text[] := '{}';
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

  -- Serialise both kinds of object for this owner only, including first saves.
  -- A row lock alone cannot protect an absent row or a free account slot.
  if op in ('agent_save', 'agent_delete', 'agent_restore', 'skill_save', 'skill_delete', 'library_import') then
    perform pg_advisory_xact_lock(hashtextextended('bird_studio:' || bird_studio.owner::text, 0));
  end if;

  if op in ('agent_save', 'agent_delete', 'agent_restore') then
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

  elsif op = 'library_import' then
    -- The server parses SKILL.md and normalizes agent specs beforehand. The authenticated
    -- owner is supplied separately. No connector, secret, source or browser history is copied.
    if jsonb_typeof(args) is distinct from 'object'
       or args - array['agents', 'skills'] <> '{}'::jsonb
       or jsonb_typeof(args->'agents') is distinct from 'array'
       or jsonb_typeof(args->'skills') is distinct from 'array' then
      raise exception 'bad_request';
    end if;
    if jsonb_array_length(args->'agents') not between 1 and 50
       or jsonb_array_length(args->'skills') > 100 then
      raise exception 'bad_request';
    end if;

    -- A mismatch or limit raises rather than returning a partial result. PostgreSQL
    -- then rolls back all prior creations in this call. Replaying a committed batch
    -- does not touch existing versions or timestamps.
    for v_spec in select value from jsonb_array_elements(args->'skills') loop
      v_id := v_spec->>'id';
      if jsonb_typeof(v_spec->'id') is distinct from 'string' or v_id = any(v_skill_ids)
         or v_spec - array['id','name','description','body','license','size'] <> '{}'::jsonb then
        raise exception 'bad_request';
      end if;
      select jsonb_strip_nulls(jsonb_build_object('id', s.id, 'name', s.name, 'description', s.description,
                'body', s.body, 'license', s.license))
        into v_old from studio.skills s where s.owner = bird_studio.owner and s.id = v_id;
      if not found then
        perform public.bird_studio('skill_save', bird_studio.owner, jsonb_build_object('skill', v_spec));
      elsif v_old is distinct from jsonb_strip_nulls(v_spec - 'size') then
        raise exception 'import_conflict';
      end if;
      v_skill_ids := array_append(v_skill_ids, v_id);
    end loop;

    for v_spec in select value from jsonb_array_elements(args->'agents') loop
      v_id := v_spec->>'id';
      if jsonb_typeof(v_spec->'id') is distinct from 'string' or v_id = any(v_agent_ids)
         or v_spec - array['id','name','description','instructions','starters','reflexion','color',
                           'tools','skills','mcp','knowledge'] <> '{}'::jsonb
         or v_spec->'mcp' is distinct from '[]'::jsonb or v_spec->'knowledge' is distinct from '[]'::jsonb
         or jsonb_typeof(v_spec->'skills') is distinct from 'array' then
        raise exception 'bad_request';
      end if;
      v_needed := v_needed || array(select jsonb_array_elements_text(v_spec->'skills'));
      select a.spec into v_old from studio.agents a where a.owner = bird_studio.owner and a.id = v_id;
      if not found then
        perform public.bird_studio('agent_save', bird_studio.owner, jsonb_build_object('agent', v_spec));
      elsif v_old is distinct from v_spec then
        raise exception 'import_conflict';
      else
        -- Finish links left incomplete by an earlier, non-atomic transfer.
        insert into studio.agent_skills (owner, agent_id, skill_id)
        select bird_studio.owner, v_id, s.id from studio.skills s
         where s.owner = bird_studio.owner and s.id in (select jsonb_array_elements_text(v_spec->'skills'))
        on conflict do nothing;
      end if;
      v_agent_ids := array_append(v_agent_ids, v_id);
    end loop;
    if not (v_needed <@ v_skill_ids and v_skill_ids <@ v_needed) then
      raise exception 'bad_request';
    end if;
    return jsonb_build_object('ok', true, 'agents', v_agent_ids, 'skills', v_skill_ids);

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
