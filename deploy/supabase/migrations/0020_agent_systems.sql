-- Bird: the agent system chosen per model by the owner (birds/web/agent_choice.py, /admin « Modèles » → « Système
-- d'agent par modèle », docs/MODELS.md § 3 bis, docs/ADMIN.md). Every instance of the server reads this row at most
-- every 30 seconds; the choice passes before the model's environment variable and its code default
-- (birds/harness/agentsystem.py).
--
-- What is stored: one row of bird.app_settings (0016_models_enabled.sql), key 'agent_systems', value
-- {"bird-35b": "guided", ...}: registry keys of birds/harness/models.py and system names only (guided | agent |
-- agent_loop). A model without an entry follows its environment variable, else its code default. Nothing about a
-- person is stored here.
--
-- Same conventions as 0016: private schema `bird`, row level security ON and no policy (no browser ever reads this
-- table), one security-definer entry point with an empty search_path, executable by service_role only.
create schema if not exists bird;

create table if not exists bird.app_settings (
  key text primary key check (key ~ '^[a-z0-9_]{1,40}$'),
  value jsonb not null,
  updated_at timestamptz not null default now()
);

alter table bird.app_settings enable row level security;
revoke all on bird.app_settings from public, anon, authenticated;

-- op 'get': {"systems": {...} | null, "updated_at"}; op 'set': writes ONE model's choice (choice null: the entry is
-- removed), answers like 'get'. One statement: two consoles never lose each other's change.
create or replace function public.bird_agent_systems(op text, model_key text, choice text)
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
    if model_key is null or model_key !~ '^[a-z0-9-]{1,40}$'
       or (choice is not null and choice !~ '^[a-z_]{1,24}$') then
      raise exception 'bad choice';
    end if;
    insert into bird.app_settings as s (key, value, updated_at)
    values ('agent_systems',
            case when choice is null then '{}'::jsonb else jsonb_build_object(model_key, choice) end, now())
    on conflict (key) do update
      set value = case when choice is null then s.value - model_key
                       else s.value || jsonb_build_object(model_key, choice) end,
          updated_at = excluded.updated_at;
  elsif op is distinct from 'get' then
    raise exception 'bad op';
  end if;
  select s.value, s.updated_at into row_value, row_at from bird.app_settings s where s.key = 'agent_systems';
  return jsonb_build_object('systems', row_value, 'updated_at', row_at);
end;
$$;

revoke all on function public.bird_agent_systems(text, text, text) from public, anon, authenticated;
grant execute on function public.bird_agent_systems(text, text, text) to service_role;
