-- Bird: « Réglages sécurisés » of the owner's console (birds/web/vault.py, docs/ADMIN.md § Réglages sécurisés).
-- The owner pastes, in /admin, the value of a setting Bird knows (BIRD_GITHUB_CLIENT_ID, BIRD_GITHUB_CLIENT_SECRET…);
-- Bird's server SEALS it (AES-256-GCM, BIRD_DATA_KEY, kept out of this database, like the workspace of 0008 and the
-- share links of 0012; associated data bound to the setting's name) and stores only the sealed bytes here.
--
-- What is stored, per setting: its name (a closed list in the code; the check below only keeps the shape), the id of
-- the data key that sealed it, the sealed bytes, and when it was set. Never the value in clear: a dump, a backup or a
-- leaked database credential alone reveals nothing. Deleting a setting deletes its row at once.
--
-- Same conventions as 0003/0004/0006/0007/0008/0012: private schema `bird`, row level security ON and no policy for
-- anon or authenticated (no browser ever reads this table: the console goes through Bird's server), security-definer
-- entry points with an empty search_path, executable by service_role only. bytea crosses JSON as base64.
create schema if not exists bird;

create table if not exists bird.vault (
  name text primary key check (name ~ '^BIRD_[A-Z0-9_]{1,60}$'),
  key_id text not null check (key_id ~ '^[a-z0-9]{1,8}$'),
  blob bytea not null check (octet_length(blob) between 29 and 4096),
  updated_at timestamptz not null default now()
);

alter table bird.vault enable row level security;
-- deny by default, explicitly: the two client roles get nothing, the server's role goes through the functions below
revoke all on bird.vault from public, anon, authenticated;

-- every sealed setting: [{name, key_id, blob (base64), updated_at}]
create or replace function public.bird_vault_list()
returns jsonb
language sql
stable
security definer
set search_path = ''
as $$
  select coalesce(jsonb_agg(jsonb_build_object(
           'name', v.name, 'key_id', v.key_id, 'blob', encode(v.blob, 'base64'), 'updated_at', v.updated_at)
         order by v.name), '[]'::jsonb)
  from bird.vault v;
$$;

-- set or replace one setting: {ok, updated_at}
create or replace function public.bird_vault_put(n text, kid text, b64 text)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_at timestamptz;
begin
  insert into bird.vault (name, key_id, blob, updated_at)
  values (n, kid, decode(b64, 'base64'), now())
  on conflict (name) do update set key_id = excluded.key_id, blob = excluded.blob, updated_at = excluded.updated_at
  returning updated_at into v_at;
  return jsonb_build_object('ok', true, 'updated_at', v_at);
end;
$$;

-- delete one setting: true when there was one
create or replace function public.bird_vault_delete(n text)
returns boolean
language plpgsql
security definer
set search_path = ''
as $$
begin
  delete from bird.vault where name = n;
  return found;
end;
$$;

revoke all on function public.bird_vault_list() from public, anon, authenticated;
revoke all on function public.bird_vault_put(text, text, text) from public, anon, authenticated;
revoke all on function public.bird_vault_delete(text) from public, anon, authenticated;
grant execute on function public.bird_vault_list() to service_role;
grant execute on function public.bird_vault_put(text, text, text) to service_role;
grant execute on function public.bird_vault_delete(text) to service_role;
