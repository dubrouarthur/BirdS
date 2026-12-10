-- Bird: the hosted models switched on by the owner (birds/web/model_switch.py, /admin « Modèles », docs/MODELS.md
-- « Activer les modèles »). A model switched off is never used, never woken, never a fallback; every instance of the
-- server reads this row at most every 30 seconds.
--
-- What is stored: one row of bird.app_settings, key 'models_enabled', value {"enabled": ["bird-35b", ...]} (registry
-- keys of birds/harness/models.py only; an empty list switches every model off: the page then says Bird is in beta).
-- No row: the deployment's BIRD_MODELS_ENABLED, else every model on. Nothing about a person is stored here.
--
-- Same conventions as 0003/0004/0006/0007/0008/0012/0013/0014: private schema `bird`, row level security ON and no
-- policy for anon or authenticated (no browser ever reads this table: the page goes through Bird's server), one
-- security-definer entry point with an empty search_path, executable by service_role only.
create schema if not exists bird;

create table if not exists bird.app_settings (
  key text primary key check (key ~ '^[a-z0-9_]{1,40}$'),
  value jsonb not null,
  updated_at timestamptz not null default now()
);

alter table bird.app_settings enable row level security;
revoke all on bird.app_settings from public, anon, authenticated;

-- op 'get': {"enabled": [...] | null, "updated_at"}; op 'set' (keys: text[]): writes the list, answers like 'get'
create or replace function public.bird_models_enabled(op text, keys text[])
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  row_value jsonb;
  row_at timestamptz;
  clean text[];
begin
  if op = 'set' then
    if keys is null or cardinality(keys) > 20 then
      raise exception 'bad keys';
    end if;
    select coalesce(array_agg(distinct k order by k), '{}')
      into clean
      from unnest(keys) as k
     where k ~ '^[a-z0-9-]{1,40}$';
    if cardinality(clean) <> (select count(distinct k) from unnest(keys) as k) then
      raise exception 'bad keys';
    end if;
    insert into bird.app_settings (key, value, updated_at)
    values ('models_enabled', jsonb_build_object('enabled', to_jsonb(clean)), now())
    on conflict (key) do update set value = excluded.value, updated_at = excluded.updated_at;
  elsif op is distinct from 'get' then
    raise exception 'bad op';
  end if;
  select s.value, s.updated_at into row_value, row_at from bird.app_settings s where s.key = 'models_enabled';
  return jsonb_build_object('enabled', row_value -> 'enabled', 'updated_at', row_at);
end;
$$;

revoke all on function public.bird_models_enabled(text, text[]) from public, anon, authenticated;
grant execute on function public.bird_models_enabled(text, text[]) to service_role;
