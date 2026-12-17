-- The publishing records (one per platform, sealed like a connector) are not MCP connectors: they neither count
-- toward the 20 nor are refused at 20. Same function as 20261215202000_personal_brief.sql, one more exemption.
-- The code works without this migration: until it is applied, the record simply counts as one of the 20.
create or replace function public.bird_connectors(op text, owner uuid, args jsonb)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_personal constant text[] := array['brief-google-gmail', 'brief-google-calendar'];
  v_free constant text[] := array['brief-google-gmail', 'brief-google-calendar', 'publish-vercel', 'publish-supabase'];
  v_spec jsonb;
  v_id text;
begin
  if bird_connectors.owner is null or not exists (select 1 from auth.users u where u.id = bird_connectors.owner) then
    raise exception 'not_found: owner';
  end if;
  args := coalesce(args, '{}'::jsonb);

  if op = 'list' then
    return jsonb_build_object('connectors', coalesce((select jsonb_agg(jsonb_build_object(
        'id', c.id, 'label', c.label, 'url', c.url,
        'auth', jsonb_strip_nulls(jsonb_build_object('kind', c.auth_kind, 'header', c.auth_header)),
        'about', c.about, 'tools', c.tools, 'has_secret', c.token_sealed is not null,
        'created_at', extract(epoch from c.created_at)) order by c.created_at)
      from studio.chat_connectors c where c.owner = bird_connectors.owner), '[]'::jsonb));

  elsif op = 'secrets' then
    return jsonb_build_object('secrets', coalesce((select jsonb_object_agg(c.id, c.token_sealed)
      from studio.chat_connectors c where c.owner = bird_connectors.owner and c.token_sealed is not null
       and c.id in (select jsonb_array_elements_text(coalesce(args->'ids', '[]'::jsonb)))), '{}'::jsonb));

  elsif op = 'reserve' then
    v_id := args->>'id';
    if v_id is null or not (v_id = any(v_personal)) or args->>'marker' is null then
      raise exception 'bad_request';
    end if;
    insert into studio.chat_connectors (owner, id, label, url, auth_kind, token_sealed, about)
    values (bird_connectors.owner, v_id,
            case when v_id = 'brief-google-gmail' then 'Gmail' else 'Google Calendar' end,
            'https://accounts.google.com', 'oauth', args->>'marker', '{"source":"personal"}'::jsonb)
    on conflict on constraint chat_connectors_pkey do nothing;
    return jsonb_build_object('ok', found);

  elsif op = 'save' then
    v_spec := args->'connector';
    v_id := v_spec->>'id';
    if v_id is null or v_id = any(v_personal) or jsonb_typeof(v_spec) <> 'object' then
      raise exception 'bad_request';
    end if;
    -- Serialize the quota check and insert for this account, even across two devices.
    perform pg_catalog.pg_advisory_xact_lock(
      pg_catalog.hashtextextended('bird_connectors:' || bird_connectors.owner::text, 0));
    if not (v_id = any(v_free))
       and not exists (select 1 from studio.chat_connectors c where c.owner = bird_connectors.owner and c.id = v_id)
       and (select count(*) from studio.chat_connectors c where c.owner = bird_connectors.owner
            and c.id <> all(v_free)) >= 20 then
      raise exception 'limit_connectors';
    end if;
    insert into studio.chat_connectors as c (owner, id, label, url, auth_kind, auth_header, token_sealed, about, tools)
    values (bird_connectors.owner, v_id, v_spec->>'label', v_spec->>'url', coalesce(v_spec->'auth'->>'kind', 'none'),
            v_spec->'auth'->>'header', args->>'token_sealed', coalesce(v_spec->'about', '{}'::jsonb),
            coalesce(v_spec->'tools', '[]'::jsonb))
    on conflict on constraint chat_connectors_pkey do update
      set label = excluded.label, url = excluded.url, auth_kind = excluded.auth_kind,
          auth_header = excluded.auth_header, token_sealed = excluded.token_sealed, about = excluded.about,
          tools = excluded.tools, updated_at = now();
    return jsonb_build_object('ok', true);

  elsif op = 'delete' then
    delete from studio.chat_connectors c where c.owner = bird_connectors.owner and c.id = args->>'id';
    return jsonb_build_object('ok', true);

  elsif op = 'swap_secret' then
    -- compare and replace: an OAuth refresh rewrites the sealed pair only if nobody did it meanwhile
    update studio.chat_connectors c set token_sealed = args->>'new', updated_at = now()
     where c.owner = bird_connectors.owner and c.id = args->>'id' and c.token_sealed is not distinct from args->>'old';
    if found then
      return jsonb_build_object('ok', true);
    end if;
    return jsonb_build_object('ok', false, 'current', (select c.token_sealed from studio.chat_connectors c
      where c.owner = bird_connectors.owner and c.id = args->>'id'));
  end if;
  raise exception 'bad_request';
end;
$$;

revoke all on function public.bird_connectors(text, uuid, jsonb) from public, anon, authenticated;
grant execute on function public.bird_connectors(text, uuid, jsonb) to service_role;
