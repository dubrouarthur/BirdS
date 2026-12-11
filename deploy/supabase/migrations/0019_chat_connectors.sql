-- The chat's MCP connectors of a signed-in person (docs/MCP.md, birds/web/studio/chat_store.py).
-- Same rules as Bird AI Studio's servers (0003_studio.sql): private schema, row level security on and no policy,
-- one security-definer entry point for the server's secret key. The secret is sealed by the server (AES-256-GCM,
-- key outside the database, bound to the owner and the server's exact URL): a dump of this table opens nothing.

create table if not exists studio.chat_connectors (
  owner uuid not null references auth.users (id) on delete cascade,
  id text not null check (id ~ '^[A-Za-z0-9_-]{6,64}$'),
  label text not null check (char_length(label) between 1 and 40),
  url text not null check (url ~ '^https?://' and char_length(url) <= 500),
  auth_kind text not null default 'none' check (auth_kind in ('none', 'bearer', 'header', 'oauth')),
  auth_header text check (auth_header is null or auth_header ~ '^[A-Za-z0-9][A-Za-z0-9-]{0,39}$'),
  token_sealed text check (token_sealed is null or (token_sealed like 'bsk1.%' and char_length(token_sealed) < 24000)),
  -- what the card showed when it was connected: publisher, source (bird | registry | address), registry name
  about jsonb not null default '{}'::jsonb check (jsonb_typeof(about) = 'object' and pg_column_size(about) < 4000),
  tools jsonb not null default '[]'::jsonb check (jsonb_typeof(tools) = 'array' and pg_column_size(tools) < 200000),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  primary key (owner, id)
);

alter table studio.chat_connectors enable row level security;
revoke all on studio.chat_connectors from public, anon, authenticated;

-- op in list | secrets | save | delete | swap_secret. Limit: 20 connectors per person.
create or replace function public.bird_connectors(op text, owner uuid, args jsonb)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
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

  elsif op = 'save' then
    v_spec := args->'connector';
    v_id := v_spec->>'id';
    if v_id is null or jsonb_typeof(v_spec) <> 'object' then
      raise exception 'bad_request';
    end if;
    if not exists (select 1 from studio.chat_connectors c where c.owner = bird_connectors.owner and c.id = v_id)
       and (select count(*) from studio.chat_connectors c where c.owner = bird_connectors.owner) >= 20 then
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
