-- Bird AI Studio (birds/web/studio, docs/STUDIO.md): a signed-in person's agents, their versions, skills and remote
-- MCP servers. Private schema, row level security on and no policy: nothing is readable or writable with a
-- publishable key; only the server's secret key (service_role) may call public.bird_studio, which filters every
-- statement by the owner the server passes (the account the server authenticated). MCP tokens arrive sealed
-- (AES-256-GCM with BIRD_STUDIO_KEY, bound to the owner and the server URL): the database never sees them in clear.
create schema if not exists studio;

create table if not exists studio.agents (
  owner uuid not null references auth.users (id) on delete cascade,
  id text not null check (id ~ '^[A-Za-z0-9_-]{6,64}$'),
  spec jsonb not null check (jsonb_typeof(spec) = 'object' and pg_column_size(spec) < 64000),
  version integer not null default 1,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  primary key (owner, id)
);

create table if not exists studio.agent_versions (
  owner uuid not null,
  agent_id text not null,
  version integer not null,
  spec jsonb not null,
  created_at timestamptz not null default now(),
  primary key (owner, agent_id, version),
  foreign key (owner, agent_id) references studio.agents (owner, id) on delete cascade
);

create table if not exists studio.skills (
  owner uuid not null references auth.users (id) on delete cascade,
  id text not null check (id ~ '^[A-Za-z0-9_-]{6,64}$'),
  name text not null check (name ~ '^[a-z0-9]+(-[a-z0-9]+)*$' and char_length(name) <= 64),
  description text not null check (char_length(description) between 1 and 1024),
  body text not null check (octet_length(body) <= 20000),
  license text check (license is null or char_length(license) <= 120),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  primary key (owner, id)
);

create table if not exists studio.agent_skills (
  owner uuid not null,
  agent_id text not null,
  skill_id text not null,
  primary key (owner, agent_id, skill_id),
  foreign key (owner, agent_id) references studio.agents (owner, id) on delete cascade,
  foreign key (owner, skill_id) references studio.skills (owner, id) on delete cascade
);
create index if not exists agent_skills_skill on studio.agent_skills (owner, skill_id);

create table if not exists studio.mcp_servers (
  owner uuid not null references auth.users (id) on delete cascade,
  id text not null check (id ~ '^[A-Za-z0-9_-]{6,64}$'),
  label text not null check (char_length(label) between 1 and 40),
  url text not null check (url ~ '^https?://' and char_length(url) <= 500),
  auth_kind text not null default 'none' check (auth_kind in ('none', 'bearer', 'header')),
  auth_header text check (auth_header is null or auth_header ~ '^[A-Za-z0-9][A-Za-z0-9-]{0,39}$'),
  token_sealed text check (token_sealed is null or (token_sealed like 'bsk1.%' and char_length(token_sealed) < 10000)),
  tools jsonb not null default '[]'::jsonb check (jsonb_typeof(tools) = 'array' and pg_column_size(tools) < 200000),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  primary key (owner, id)
);

alter table studio.agents enable row level security;
alter table studio.agent_versions enable row level security;
alter table studio.skills enable row level security;
alter table studio.agent_skills enable row level security;
alter table studio.mcp_servers enable row level security;
revoke all on schema studio from public, anon, authenticated;
revoke all on all tables in schema studio from public, anon, authenticated;

-- One entry point, one operation per call (like public.bird_quota): op in
-- library | agent_save | agent_delete | agent_versions | agent_restore | skill_save | skill_delete |
-- server_save | server_delete | server_secrets. Limits: 50 agents, 100 skills, 20 servers, 30 versions per agent.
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
    v_id := v_spec->>'id';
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
