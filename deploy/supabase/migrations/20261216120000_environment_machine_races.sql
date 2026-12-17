-- Atelier machines: two races closed in the store itself (docs/AUDIT-2026-12-15-sandbox.md, SBX-10).
--
-- 1. machine_update no longer brings a row back to « preparing » or « ready » once it was put away (« stored ») or
--    failed (« unavailable »). Before, a request that was still creating a machine could revive the row that
--    another request had just put away, without the per-account cap being checked again.
-- 2. machine_delete takes an optional nonce: with it, only the row the caller observed is deleted. Before, a
--    destroy deleted whatever row was there after its provider call, including a replacement claimed meanwhile,
--    whose machine then had no row to put it away.
--
-- The function is re-created in full (as 0023 did); nothing else changes. Idempotent. The application works with
-- or without this migration: without it the two guards are those of birds/workshop/lifecycle.py only.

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
       -- a row that is no longer live (put away, failed) is never brought back by the request that was creating
       -- its machine: only a claim, which checks the caps in its own statement, makes a row live
       and (m.state in ('preparing', 'ready') or coalesce(v_state, m.state) not in ('preparing', 'ready'))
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
    -- with a nonce: only the row the caller observed (a replacement claimed meanwhile keeps its row); ok says
    -- whether the row is gone or was the observed one. Without a nonce: as before.
    if args ? 'nonce' then
      delete from bird.environment_machines m
       where m.owner = bird_environments.owner and m.ws = v_ws and m.nonce = args->>'nonce';
      if found then
        return jsonb_build_object('ok', true);
      end if;
      perform 1 from bird.environment_machines m where m.owner = bird_environments.owner and m.ws = v_ws;
      return jsonb_build_object('ok', not found);
    end if;
    delete from bird.environment_machines m where m.owner = bird_environments.owner and m.ws = v_ws;
    return jsonb_build_object('ok', true);
  end if;
  raise exception 'bad_request';
end;
$$;

revoke all on function public.bird_environments(text, uuid, jsonb) from public, anon, authenticated;
grant execute on function public.bird_environments(text, uuid, jsonb) to service_role;
