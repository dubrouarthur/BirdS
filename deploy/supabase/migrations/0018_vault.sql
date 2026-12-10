-- Bird: « Réglages sécurisés » of the owner's console (birds/web/vault.py, docs/ADMIN.md § Réglages sécurisés).
-- The owner pastes, in /admin, the value of a setting Bird knows (BIRD_GITHUB_CLIENT_ID, BIRD_GITHUB_CLIENT_SECRET…);
-- Bird's server SEALS it (AES-256-GCM, BIRD_DATA_KEY, kept out of this database, like the workspace of 0008 and the
-- share links of 0012; associated data bound to the setting's name) and stores only the sealed bytes here.
--
-- What is stored, per setting: its name (a closed list in the code; the check below only keeps the shape), the id of
-- the data key that sealed it, the sealed bytes, its revision, and when it was set. Never the value in clear: a dump,
-- a backup or a leaked database credential alone reveals nothing. Deleting a setting deletes its row at once.
--
-- Numbered 0018: three other branches claim 0015 (chat connectors, code projects, models enabled); 0015-0017 are
-- left to them, whatever order they merge in.
--
-- Replay (an older sealed value put back): the revision is sealed WITH the value (birds/web/vault.py) and must equal
-- the row's ``rev``; ``bird.vault_rev`` keeps the highest revision ever written per name (deletes included) and
-- bird_vault_put refuses any revision that is not above it, so a holder of the secret key, who only reaches these
-- functions, cannot put an old blob back. Someone with raw SQL access (a restored backup) can rewind both: the running
-- instances keep the highest revision they have seen and refuse a lower one (vault.py, ``rolled_back``).
--
-- Same conventions as 0003/0004/0006/0007/0008/0012: private schema `bird`, row level security ON and no policy for
-- anon or authenticated (no browser ever reads this table: the console goes through Bird's server), security-definer
-- entry points with an empty search_path, executable by service_role only. bytea crosses JSON as base64.
create schema if not exists bird;

create table if not exists bird.vault (
  name text primary key check (name ~ '^BIRD_[A-Z0-9_]{1,60}$'),
  key_id text not null check (key_id ~ '^[a-z0-9]{1,8}$'),
  blob bytea not null check (octet_length(blob) between 29 and 4096),
  rev bigint not null check (rev > 0),
  updated_at timestamptz not null default now()
);

-- the highest revision ever written per name, kept after a delete (a deleted secret cannot be replayed either)
create table if not exists bird.vault_rev (
  name text primary key check (name ~ '^BIRD_[A-Z0-9_]{1,60}$'),
  rev bigint not null check (rev > 0)
);

alter table bird.vault enable row level security;
alter table bird.vault_rev enable row level security;
-- deny by default, explicitly: the two client roles get nothing, the server's role goes through the functions below
revoke all on bird.vault from public, anon, authenticated;
revoke all on bird.vault_rev from public, anon, authenticated;

-- every sealed setting: [{name, key_id, blob (base64), rev, updated_at}]
create or replace function public.bird_vault_list()
returns jsonb
language sql
stable
security definer
set search_path = ''
as $$
  select coalesce(jsonb_agg(jsonb_build_object(
           'name', v.name, 'key_id', v.key_id, 'blob', encode(v.blob, 'base64'), 'rev', v.rev,
           'updated_at', v.updated_at)
         order by v.name), '[]'::jsonb)
  from bird.vault v;
$$;

-- set or replace one setting: {ok, updated_at} or {ok: false, reason: stale | changed}
--   r: the revision sealed with the value, above every revision this name ever had (else « stale »);
--   expect: when given, the row's current revision must be this one (compare-and-swap of the rekey script, else
--   « changed »: the owner wrote meanwhile).
create or replace function public.bird_vault_put(n text, kid text, b64 text, r bigint, expect bigint default null)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_at timestamptz;
  v_high bigint;
  v_cur bigint;
begin
  select h.rev into v_high from bird.vault_rev h where h.name = n for update;
  if v_high is not null and r <= v_high then
    return jsonb_build_object('ok', false, 'reason', 'stale');
  end if;
  if expect is not null then
    select v.rev into v_cur from bird.vault v where v.name = n for update;
    if v_cur is distinct from expect then
      return jsonb_build_object('ok', false, 'reason', 'changed');
    end if;
  end if;
  insert into bird.vault (name, key_id, blob, rev, updated_at)
  values (n, kid, decode(b64, 'base64'), r, now())
  on conflict (name) do update
    set key_id = excluded.key_id, blob = excluded.blob, rev = excluded.rev, updated_at = excluded.updated_at
  returning updated_at into v_at;
  insert into bird.vault_rev (name, rev) values (n, r)
  on conflict (name) do update set rev = greatest(bird.vault_rev.rev, excluded.rev);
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
revoke all on function public.bird_vault_put(text, text, text, bigint, bigint) from public, anon, authenticated;
revoke all on function public.bird_vault_delete(text) from public, anon, authenticated;
grant execute on function public.bird_vault_list() to service_role;
grant execute on function public.bird_vault_put(text, text, text, bigint, bigint) to service_role;
grant execute on function public.bird_vault_delete(text) to service_role;
