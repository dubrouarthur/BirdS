-- Some workspaces already have a newer account closure RPC but never ran 0013.
-- Install just its encrypted storage before 20261213020300. A normal installation
-- already has the table. Preserve its policy, data, revision sequence and bird_forget.
do $projects$
begin
  if to_regclass('bird.ws_projects') is null then
    if to_regclass('bird.ws_rev') is null then
      raise exception 'Apply workspace storage before project sync';
    end if;
    create table bird.ws_projects (
      user_id uuid not null references auth.users (id) on delete cascade,
      id text not null check (id ~ '^p[A-Za-z0-9_-]{4,40}$'),
      rev bigint not null,
      deleted boolean not null default false,
      updated bigint not null,
      key_id text check (key_id is null or key_id ~ '^[a-z0-9]{1,8}$'),
      body bytea check (body is null or octet_length(body) < 1000000),
      server_at timestamptz not null default now(),
      primary key (user_id, id),
      check (deleted or (key_id is not null and body is not null))
    );
    create index ws_projects_tomb on bird.ws_projects (server_at) where deleted;
    create index ws_projects_key on bird.ws_projects (key_id);
    alter table bird.ws_projects enable row level security;
    revoke all on bird.ws_projects from public, anon, authenticated;
  end if;
end;
$projects$;
