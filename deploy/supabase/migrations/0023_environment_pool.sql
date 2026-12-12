-- Bird: the Atelier's warm pool (birds/workshop/lifecycle.py « THE WARM POOL », docs/ATELIER.md « Réserve chaude »).
-- Applies after 0022_environments.sql. Idempotent: it may be played again.
--
-- bird.environment_pool: machines started from the golden checkpoint, runner ready, assigned to NOBODY. A row is
-- deleted in the very statement that hands its machine to an account (machine_claim with "pool": true, under the same
-- lock as the caps): a pool machine is never given to two accounts and never given back. The fleet cap counts the
-- account machines AND the pool.
--
-- NO SECRET IS STORED: a pool machine's token is derived by the server from its own key and the pool row's nonce
-- (lifecycle.pool_token); once taken, the account's row keeps that nonce in `pool` so that the server derives the
-- same token for that account, and for no other. A dump of these tables opens nothing.
--
-- Same conventions as 0022: private schema `bird`, row level security ON and no policy, one security-definer entry
-- point (re-created here in full, with the pool operations), executable by service_role only.
-- NOT APPLIED to production by its author: the owner reads it, then applies it.
create schema if not exists bird;

create table if not exists bird.environment_pool (
  nonce text primary key check (nonce ~ '^[0-9a-f]{32}$'),
  state text not null default 'preparing' check (state in ('preparing', 'ready')),
  machine_id text check (machine_id is null or char_length(machine_id) between 1 and 120),
  url text check (url is null or (url ~ '^https://[a-z0-9.-]+$' and char_length(url) <= 300)),
  policy text not null default '' check (char_length(policy) <= 64),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create index if not exists environment_pool_ready on bird.environment_pool (policy, created_at) where state = 'ready';

alter table bird.environment_machines add column if not exists pool text;
do $$
begin
  if not exists (select 1 from pg_constraint where conname = 'environment_machines_pool') then
    alter table bird.environment_machines
      add constraint environment_machines_pool check (pool is null or pool ~ '^[0-9a-f]{32}$');
  end if;
end;
$$;

alter table bird.environment_pool enable row level security;
revoke all on bird.environment_pool from public, anon, authenticated;

-- A machine row as the server reads it (times as seconds since the epoch).
create or replace function bird.environment_machine_json(m bird.environment_machines)
returns jsonb
language sql
stable
set search_path = ''
as $$
  select jsonb_build_object(
    'owner', m.owner, 'ws', m.ws, 'state', m.state, 'machine_id', m.machine_id, 'url', m.url, 'nonce', m.nonce,
    'policy', m.policy, 'failures', m.failures, 'retry_at', extract(epoch from m.retry_at),
    'created_at', extract(epoch from m.created_at), 'updated_at', extract(epoch from m.updated_at),
    'last_used_at', extract(epoch from m.last_used_at), 'kept_at', extract(epoch from m.kept_at), 'pool', m.pool);
$$;

revoke all on function bird.environment_machine_json(bird.environment_machines) from public, anon, authenticated;

-- A pool row as the server reads it.
create or replace function bird.environment_pool_json(p bird.environment_pool)
returns jsonb
language sql
stable
set search_path = ''
as $$
  select jsonb_build_object(
    'nonce', p.nonce, 'state', p.state, 'machine_id', p.machine_id, 'url', p.url, 'policy', p.policy,
    'created_at', extract(epoch from p.created_at), 'updated_at', extract(epoch from p.updated_at));
$$;

revoke all on function bird.environment_pool_json(bird.environment_pool) from public, anon, authenticated;

-- op in: list | save | delete                                   (policies; 20 per account)
--        machine_get | machine_claim | machine_update | machine_touch | machine_delete | machine_list
--        machine_idle                                           (every account: owner is null)
--        pool_list | pool_add | pool_update | pool_delete         (the warm pool, nobody's: owner is null)
create or replace function public.bird_environments(op text, owner uuid, args jsonb)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_spec jsonb;
  v_id text;
  v_ws text;
  v_nonce text;
  v_row bird.environment_machines;
  v_found boolean;
  v_stale interval;
  v_previous text;
  v_state text;
  v_pool bird.environment_pool;
  v_pooled boolean := false;
  v_live int;
begin
  args := coalesce(args, '{}'::jsonb);

  if op = 'machine_idle' then
    return jsonb_build_object('machines', coalesce((select jsonb_agg(bird.environment_machine_json(m))
      from (select * from bird.environment_machines x
             where (x.state = 'ready'
                    and x.last_used_at < now() - make_interval(secs => coalesce((args->>'idle_s')::float8, 1800)))
                or (x.state = 'preparing'
                    and x.updated_at < now() - make_interval(secs => coalesce((args->>'stale_s')::float8, 600)))
             order by x.last_used_at
             limit least(coalesce((args->>'limit')::int, 50), 500)) m), '[]'::jsonb));
  end if;

  if op in ('pool_list', 'pool_add', 'pool_update', 'pool_delete') then
    if op = 'pool_list' then
      return jsonb_build_object('pool', coalesce((select jsonb_agg(bird.environment_pool_json(p) order by p.created_at)
        from bird.environment_pool p), '[]'::jsonb));
    end if;
    v_nonce := args->>'nonce';
    if v_nonce is null or v_nonce !~ '^[0-9a-f]{32}$' then
      raise exception 'bad_request';
    end if;
    if op = 'pool_add' then
      -- the same lock as the claims: the fleet cap counts the account machines AND the pool
      perform pg_advisory_xact_lock(hashtextextended('bird_environments:claim', 0));
      if (select count(*) from bird.environment_pool) >= coalesce((args->>'size')::int, 2) then
        return jsonb_build_object('added', false, 'reason', 'full');
      end if;
      if (select count(*) from bird.environment_machines m where m.state in ('preparing', 'ready'))
         + (select count(*) from bird.environment_pool) >= coalesce((args->>'fleet_cap')::int, 40) then
        return jsonb_build_object('added', false, 'reason', 'fleet');
      end if;
      begin
        insert into bird.environment_pool (nonce, policy) values (v_nonce, coalesce(args->>'policy', ''))
        returning * into v_pool;
      exception when unique_violation or check_violation then
        raise exception 'bad_request';
      end;
      return jsonb_build_object('added', true, 'row', bird.environment_pool_json(v_pool));
    elsif op = 'pool_update' then
      v_state := args->>'state';
      if v_state is not null and v_state not in ('preparing', 'ready') then
        raise exception 'bad_request';
      end if;
      update bird.environment_pool p
         set state = coalesce(v_state, p.state),
             machine_id = case when args ? 'machine_id' then args->>'machine_id' else p.machine_id end,
             url = case when args ? 'url' then args->>'url' else p.url end,
             updated_at = now()
       where p.nonce = v_nonce
      returning * into v_pool;
      if found then
        return jsonb_build_object('ok', true, 'row', bird.environment_pool_json(v_pool));
      end if;
      return jsonb_build_object('ok', false);
    else
      -- ok: this call took the row out; false: already gone (taken by a claim): the caller leaves its machine alone
      delete from bird.environment_pool p where p.nonce = v_nonce;
      return jsonb_build_object('ok', found);
    end if;
  end if;

  if bird_environments.owner is null
     or not exists (select 1 from auth.users u where u.id = bird_environments.owner) then
    raise exception 'not_found: owner';
  end if;

  if op = 'list' then
    return jsonb_build_object('environments', coalesce((select jsonb_agg(jsonb_build_object(
        'v', 1, 'id', e.id, 'name', e.name, 'level', e.level, 'network', e.network, 'hosts', e.hosts,
        'variables', e.variables, 'setup', e.setup, 'scope', e.scope, 'project', e.project,
        'default', e.is_default, 'created_at', extract(epoch from e.created_at),
        'updated_at', extract(epoch from e.updated_at)) order by e.created_at, e.id)
      from bird.environments e where e.owner = bird_environments.owner), '[]'::jsonb));

  elsif op = 'save' then
    v_spec := args->'environment';
    v_id := v_spec->>'id';
    if v_id is null or jsonb_typeof(v_spec) <> 'object' then
      raise exception 'bad_request';
    end if;
    -- one account's saves in turn: the limit and « one default » are decided without a race
    perform pg_advisory_xact_lock(hashtextextended('bird_environments:' || bird_environments.owner::text, 0));
    if not exists (select 1 from bird.environments e where e.owner = bird_environments.owner and e.id = v_id)
       and (select count(*) from bird.environments e where e.owner = bird_environments.owner) >= 20 then
      raise exception 'limit_environments';
    end if;
    if coalesce((v_spec->>'default')::boolean, false) then
      update bird.environments e set is_default = false
       where e.owner = bird_environments.owner and e.is_default and e.id <> v_id;
    end if;
    begin
      insert into bird.environments as e (owner, id, name, level, network, hosts, variables, setup, scope, project,
                                          is_default)
      values (bird_environments.owner, v_id, v_spec->>'name', v_spec->>'level', coalesce(v_spec->>'network', 'none'),
              coalesce(v_spec->'hosts', '[]'::jsonb), coalesce(v_spec->'variables', '{}'::jsonb),
              coalesce(v_spec->>'setup', ''), coalesce(v_spec->>'scope', 'account'), coalesce(v_spec->>'project', ''),
              coalesce((v_spec->>'default')::boolean, false))
      on conflict on constraint environments_pkey do update
        set name = excluded.name, level = excluded.level, network = excluded.network, hosts = excluded.hosts,
            variables = excluded.variables, setup = excluded.setup, scope = excluded.scope,
            project = excluded.project, is_default = excluded.is_default, updated_at = now();
    exception when check_violation or unique_violation or not_null_violation then
      raise exception 'bad_request';
    end;
    return jsonb_build_object('ok', true);

  elsif op = 'delete' then
    delete from bird.environments e where e.owner = bird_environments.owner and e.id = args->>'id';
    return jsonb_build_object('ok', true);

  elsif op = 'machine_list' then
    return jsonb_build_object('machines', coalesce((select jsonb_agg(bird.environment_machine_json(m)
        order by m.created_at) from bird.environment_machines m where m.owner = bird_environments.owner),
      '[]'::jsonb));
  end if;

  v_ws := args->>'ws';
  if v_ws is null or v_ws !~ '^[0-9a-f]{64}$' then
    raise exception 'bad_request';
  end if;

  if op = 'machine_get' then
    select * into v_row from bird.environment_machines m where m.owner = bird_environments.owner and m.ws = v_ws;
    return jsonb_build_object('machine', case when found then bird.environment_machine_json(v_row) end);

  elsif op = 'machine_claim' then
    v_nonce := args->>'nonce';
    if v_nonce is null or v_nonce !~ '^[0-9a-f]{32}$' then
      raise exception 'bad_request';
    end if;
    v_stale := make_interval(secs => coalesce((args->>'stale_s')::float8, 180));
    -- every claim in turn: the two caps count rows of other accounts and other projects
    perform pg_advisory_xact_lock(hashtextextended('bird_environments:claim', 0));
    select * into v_row from bird.environment_machines m
     where m.owner = bird_environments.owner and m.ws = v_ws for update;
    v_found := found;
    if v_found and not coalesce((args->>'force')::boolean, false) then
      if v_row.state = 'ready' then
        return jsonb_build_object('claimed', false, 'reason', 'ready', 'machine', bird.environment_machine_json(v_row));
      elsif v_row.state = 'preparing' and v_row.updated_at >= now() - v_stale then
        return jsonb_build_object('claimed', false, 'reason', 'preparing',
                                  'machine', bird.environment_machine_json(v_row));
      elsif v_row.state = 'unavailable' and v_row.retry_at is not null and v_row.retry_at > now() then
        return jsonb_build_object('claimed', false, 'reason', 'backoff',
                                  'machine', bird.environment_machine_json(v_row));
      end if;
    end if;
    if (select count(*) from bird.environment_machines m
         where m.owner = bird_environments.owner and m.ws <> v_ws and m.state in ('preparing', 'ready'))
       >= coalesce((args->>'cap')::int, 2) then
      return jsonb_build_object('claimed', false, 'reason', 'cap',
                                'machine', case when v_found then bird.environment_machine_json(v_row) end);
    end if;
    -- the warm pool: the oldest ready machine of this policy, still young enough, taken in this statement (a pool
    -- row is deleted here: never given to two accounts, never given back)
    if coalesce((args->>'pool')::boolean, false) then
      delete from bird.environment_pool p
       where p.nonce = (select q.nonce from bird.environment_pool q
                         where q.state = 'ready' and q.machine_id is not null
                           and q.policy = coalesce(args->>'policy', '')
                           and q.created_at >= now() - make_interval(secs => coalesce((args->>'pool_max_age_s')::float8, 1500))
                         order by q.created_at limit 1 for update skip locked)
      returning * into v_pool;
      v_pooled := found;
    end if;
    -- the pool counts in the fleet; a pool machine handed over changes nothing to the count
    if not v_pooled then
      select count(*) into v_live from bird.environment_machines m
       where not (m.owner = bird_environments.owner and m.ws = v_ws) and m.state in ('preparing', 'ready');
      if v_live + (select count(*) from bird.environment_pool) >= coalesce((args->>'fleet_cap')::int, 40) then
        return jsonb_build_object('claimed', false, 'reason', 'fleet',
                                  'machine', case when v_found then bird.environment_machine_json(v_row) end);
      end if;
    end if;
    v_previous := case when v_found then v_row.machine_id end;
    insert into bird.environment_machines as m (owner, ws, state, nonce, policy, machine_id, url, pool)
    values (bird_environments.owner, v_ws, 'preparing', v_nonce, coalesce(args->>'policy', ''),
            case when v_pooled then v_pool.machine_id end, case when v_pooled then v_pool.url end,
            case when v_pooled then v_pool.nonce end)
    on conflict on constraint environment_machines_pkey do update
      set state = 'preparing', machine_id = excluded.machine_id, url = excluded.url, pool = excluded.pool,
          nonce = excluded.nonce, policy = excluded.policy,
          retry_at = null, updated_at = now(), last_used_at = now(), kept_at = now()
    returning * into v_row;
    return jsonb_build_object('claimed', true, 'machine', bird.environment_machine_json(v_row),
                              'previous', v_previous, 'pooled', v_pooled);

  elsif op = 'machine_update' then
    -- compare-and-set on the claim's nonce: the loser of a race never overwrites the winner
    v_state := args->>'state';
    if v_state is not null and v_state not in ('preparing', 'ready', 'stored', 'unavailable') then
      raise exception 'bad_request';
    end if;
    update bird.environment_machines m
       set state = coalesce(v_state, m.state),
           machine_id = case when args ? 'machine_id' then args->>'machine_id' else m.machine_id end,
           url = case when args ? 'url' then args->>'url' else m.url end,
           pool = case when args ? 'pool' then args->>'pool' else m.pool end,
           failures = coalesce((args->>'failures')::int, m.failures),
           retry_at = case when (args->>'retry_s') is not null
                           then now() + make_interval(secs => (args->>'retry_s')::float8) end,
           updated_at = now(),
           last_used_at = case when coalesce(v_state, m.state) = 'ready' then now() else m.last_used_at end
     where m.owner = bird_environments.owner and m.ws = v_ws and m.nonce = args->>'nonce'
    returning * into v_row;
    if found then
      return jsonb_build_object('ok', true, 'machine', bird.environment_machine_json(v_row));
    end if;
    select * into v_row from bird.environment_machines m where m.owner = bird_environments.owner and m.ws = v_ws;
    return jsonb_build_object('ok', false, 'machine', case when found then bird.environment_machine_json(v_row) end);

  elsif op = 'machine_touch' then
    update bird.environment_machines m
       set last_used_at = now(),
           kept_at = case when coalesce((args->>'kept')::boolean, false) then now() else m.kept_at end
     where m.owner = bird_environments.owner and m.ws = v_ws and m.state = 'ready';
    return jsonb_build_object('ok', found);

  elsif op = 'machine_delete' then
    delete from bird.environment_machines m where m.owner = bird_environments.owner and m.ws = v_ws;
    return jsonb_build_object('ok', true);
  end if;
  raise exception 'bad_request';
end;
$$;

revoke all on function public.bird_environments(text, uuid, jsonb) from public, anon, authenticated;
grant execute on function public.bird_environments(text, uuid, jsonb) to service_role;
