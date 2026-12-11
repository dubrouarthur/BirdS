-- Bird: the image generation endpoints chosen by the owner (birds/web/admin_images.py, /admin/images « Génération
-- d'image — endpoints », docs/IMAGES.md). Every instance of the server reads this row at most every 30 seconds; a
-- stored list passes before the environment's (BIRD_IMAGE_*) and the built-in default.
--
-- What is stored: one row of bird.app_settings (0016_models_enabled.sql), key 'image_endpoints', value a JSON array
-- of at most 12 entries {id, label, kind, base_url, model, key_env, enabled, default, provider, steps, license}.
-- key_env is the NAME of the environment variable that holds the key: a key itself is never stored here (the server
-- refuses any entry with another field). Nothing about a person is stored here.
--
-- Same conventions as 0016 and 0020: private schema `bird`, row level security ON and no policy, one
-- security-definer entry point with an empty search_path, executable by service_role only.
create schema if not exists bird;

create table if not exists bird.app_settings (
  key text primary key check (key ~ '^[a-z0-9_]{1,40}$'),
  value jsonb not null,
  updated_at timestamptz not null default now()
);

alter table bird.app_settings enable row level security;
revoke all on bird.app_settings from public, anon, authenticated;

-- op 'get': {"endpoints": [...] | null, "updated_at"}; op 'set': replaces the list (value null: the row is removed,
-- the environment decides again), answers like 'get'.
create or replace function public.bird_image_endpoints(op text, value jsonb)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  row_value jsonb;
  row_at timestamptz;
begin
  if op = 'set' then
    if value is null then
      delete from bird.app_settings s where s.key = 'image_endpoints';
    elsif jsonb_typeof(value) <> 'array' or jsonb_array_length(value) > 12 or pg_column_size(value) > 16384 then
      raise exception 'bad list';
    else
      insert into bird.app_settings as s (key, value, updated_at)
      values ('image_endpoints', value, now())
      on conflict (key) do update set value = excluded.value, updated_at = excluded.updated_at;
    end if;
  elsif op is distinct from 'get' then
    raise exception 'bad op';
  end if;
  select s.value, s.updated_at into row_value, row_at from bird.app_settings s where s.key = 'image_endpoints';
  return jsonb_build_object('endpoints', row_value, 'updated_at', row_at);
end;
$$;

revoke all on function public.bird_image_endpoints(text, jsonb) from public, anon, authenticated;
grant execute on function public.bird_image_endpoints(text, jsonb) to service_role;
