-- Service-only account subscriptions. Prices are display metadata in EUR cents per month.
-- Existing members keep the tier and deployment limits they had before this migration.
create table if not exists bird.subscription_plans (
  id text primary key check (id ~ '^[a-z][a-z0-9_]{0,23}$'),
  name text not null check (char_length(name) between 1 and 50 and btrim(name) <> '' and name !~ '[[:cntrl:]]'),
  tier text not null check (tier in ('anon','free','pro')),
  price_cents integer check (price_cents between 0 and 10000000),
  messages integer check (messages between 0 and 1000000),
  agent integer check (agent between 0 and 1000000),
  access jsonb not null default '{}'::jsonb,
  status text not null check (status in ('draft','active','archived')),
  version integer not null default 1 check (version > 0),
  check (id not in ('anon','free','pro') or (status = 'active' and tier = id)),
  check ((id = 'anon') = (tier = 'anon')),
  check (id <> 'anon' or (name = 'Non connecté' and price_cents is not distinct from 0
                           and access->>'images' is null)),
  check (jsonb_typeof(access) = 'object'
         and access - array['max_reflexion','chat','agent','files','studio','office','connectors','images'] = '{}'::jsonb
         and not jsonb_path_exists(access - array['max_reflexion','images'], 'strict $.* ? (@.type() != "boolean")')
         and (not (access ? 'max_reflexion') or (jsonb_typeof(access->'max_reflexion') = 'string'
              and access->>'max_reflexion' in ('colibri','hirondelle','faucon','chouette','albatros')))
         and (not (access ? 'images') or access->'images' = 'null'::jsonb
              or (jsonb_typeof(access->'images') = 'number' and access->>'images' ~ '^([0-9]{1,3}|1000)$'))),
  check ((messages is not null and agent is not null and (messages = 0 or agent <= messages))
         or (messages is null and agent is null and id in ('anon','free','pro')))
);

insert into bird.subscription_plans (id, name, tier, price_cents, status)
values ('anon','Non connecté','anon',0,'active'), ('free','Free','free',0,'active'),
       ('pro','Premium','pro',1999,'active')
on conflict (id) do nothing;

create table if not exists bird.member_subscriptions (
  user_id uuid primary key references bird.profiles(id) on delete cascade,
  plan_id text not null references bird.subscription_plans(id) check (plan_id not in ('anon','free','pro'))
);
create index if not exists member_subscriptions_plan on bird.member_subscriptions(plan_id);
alter table bird.subscription_plans enable row level security;
alter table bird.member_subscriptions enable row level security;

-- A missing profile has the same default as bird_member and bird_admin_users. Never materialize it on read.
create or replace view bird.member_plan_ids with (security_invoker = true) as
select u.id as user_id, coalesce(m.plan_id, case when pr.tier = 'pro' then 'pro' else 'free' end) as plan_id
  from auth.users u
  left join bird.profiles pr on pr.id = u.id
  left join bird.member_subscriptions m on m.user_id = u.id
 where u.deleted_at is null;

revoke all on bird.subscription_plans, bird.member_subscriptions, bird.member_plan_ids
  from public, anon, authenticated, service_role;

create or replace function public.bird_subscriptions(op text, p jsonb)
returns jsonb language plpgsql security definer set search_path = ''
as $$
declare
  invalid constant jsonb := '{"ok":false,"code":"invalid"}';
  conflict constant jsonb := '{"ok":false,"code":"conflict"}';
  missing constant jsonb := '{"ok":false,"code":"not_found"}';
  result jsonb := '{"ok":true}';
  today date;
  member_id uuid;
  requested uuid[];
  item jsonb;
  key text;
  new_id text;
  previous_id text;
  current_plan bird.subscription_plans;
  revision integer;
  plans jsonb;
  member_counts jsonb;
  daily jsonb;
begin
  if op is null or op not in ('anon','list','save','assign','assignments','history')
     or jsonb_typeof(p) is distinct from 'object' or coalesce(p->>'day','') !~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$' then
    return invalid;
  end if;
  today := (p->>'day')::date;
  foreach key in array array['anon','free','pro'] loop
    if op = 'anon' and (key = 'pro' or (key = 'free' and not (p->'defaults' ? 'free'))) then continue; end if;
    item := p->'defaults'->key;
    if jsonb_typeof(item->'messages') is distinct from 'number' or (item->>'messages') !~ '^[0-9]+$'
       or jsonb_typeof(item->'agent') is distinct from 'number' or (item->>'agent') !~ '^[0-9]+$' then
      return invalid;
    end if;
    perform (item->>'messages')::integer, (item->>'agent')::integer;
  end loop;

  if op = 'anon' then
    new_id := 'anon';
    -- If requested, give sign-up the current Free quotas without returning the full price book.
    if p->'defaults' ? 'free' then
      select jsonb_build_object('messages', coalesce(s.messages,(p#>>'{defaults,free,messages}')::integer),
                                'agent', coalesce(s.agent,(p#>>'{defaults,free,agent}')::integer))
        into item from bird.subscription_plans s where s.id = 'free';
      result := result || jsonb_build_object('offer', item);
    end if;
  elsif op = 'assignments' then
    if jsonb_typeof(p->'uids') is distinct from 'array' or jsonb_array_length(p->'uids') > 200 then
      return invalid;
    end if;
    if exists (select from jsonb_array_elements(p->'uids') as j(value) where jsonb_typeof(value) <> 'string') then
      return invalid;
    end if;
    requested := array(select value::uuid from jsonb_array_elements_text(p->'uids'));
    return result || jsonb_build_object('assignments', coalesce((
      select jsonb_object_agg(m.user_id, m.plan_id)
        from bird.member_plan_ids m where m.user_id = any(requested)), '{}'::jsonb));
  end if;

  if op in ('assign','history') then
    if jsonb_typeof(p->'uid') is distinct from 'string' then return invalid; end if;
    member_id := (p->>'uid')::uuid;
    if op = 'assign' then
      -- Same per-member lock as metering and legacy assignments, even when no profile exists yet.
      perform pg_advisory_xact_lock(hashtextextended('bird_subscription:' || member_id::text, 0));
    end if;
    select m.plan_id into previous_id from bird.member_plan_ids m where m.user_id = member_id;
    if not found then return missing; end if;
    new_id := previous_id;
  end if;

  if op = 'assign' then
    new_id := p->>'plan_id';
    if jsonb_typeof(p->'plan_id') is distinct from 'string' or new_id = 'anon'
       or new_id !~ '^[a-z][a-z0-9_]{0,23}$'
       or (p ? 'previous' and (jsonb_typeof(p->'previous') <> 'string' or p->>'previous' = 'anon'
                                or (p->>'previous') !~ '^[a-z][a-z0-9_]{0,23}$')) then
      return invalid;
    end if;
    if p ? 'previous' and p->>'previous' <> previous_id then return conflict; end if;
    select * into current_plan from bird.subscription_plans where id = new_id for share;
    if not found then return missing; end if;
    if current_plan.status <> 'active' then return invalid; end if;
    insert into bird.profiles (id, tier) values (member_id, current_plan.tier)
      on conflict (id) do update set tier = excluded.tier;
    if new_id in ('free','pro') then
      delete from bird.member_subscriptions where user_id = member_id;
    else
      insert into bird.member_subscriptions (user_id, plan_id) values (member_id, new_id)
        on conflict (user_id) do update set plan_id = excluded.plan_id;
    end if;
  elsif op = 'save' then
    item := p->'plan';
    if jsonb_typeof(item) is distinct from 'object' then return invalid; end if;
    foreach key in array array['id','name','tier','status'] loop
      if jsonb_typeof(item->key) is distinct from 'string' then return invalid; end if;
    end loop;
    foreach key in array array['price_cents','messages','agent','version'] loop
      if key = 'price_cents' and item->key = 'null'::jsonb then continue; end if;
      if jsonb_typeof(item->key) is distinct from 'number' or (item->>key) !~ '^[0-9]+$' then return invalid; end if;
    end loop;
    new_id := item->>'id';
    revision := (item->>'version')::integer;
    if revision = 0 then
      insert into bird.subscription_plans (id, name, tier, price_cents, messages, agent, status, access)
        values (new_id, item->>'name', item->>'tier', (item->>'price_cents')::integer,
                (item->>'messages')::integer, (item->>'agent')::integer, item->>'status',
                coalesce(item->'access','{}'::jsonb))
        on conflict (id) do nothing;
      if not found then return conflict; end if;
    else
      select * into current_plan from bird.subscription_plans where id = new_id for update;
      if not found then return missing; end if;
      if current_plan.version <> revision then return conflict; end if;
      if (item->>'tier' <> current_plan.tier or item->>'status' <> 'active')
         and exists (select from bird.member_subscriptions where plan_id = new_id) then
        return '{"ok":false,"code":"in_use"}';
      end if;
      update bird.subscription_plans
         set name = item->>'name', tier = item->>'tier', price_cents = (item->>'price_cents')::integer,
             messages = (item->>'messages')::integer, agent = (item->>'agent')::integer,
             status = item->>'status', version = version + 1, access = coalesce(item->'access', access)
       where id = new_id;
    end if;
  end if;

  if op in ('list','history') then
    select jsonb_agg(jsonb_build_object('day', today - i, 'messages', coalesce(t.messages,0),
                                        'agent', coalesce(t.agent,0), 'active', coalesce(t.active,0))
                     order by i desc) into daily
      from generate_series(0,29) as days(i)
      left join (
        select u.day, sum(u.messages) as messages, sum(u.agent) as agent, count(*) as active
          from bird.usage_daily u
         where u.day between today - 29 and today and (u.messages > 0 or u.agent > 0)
           and (member_id is null or u.user_id = member_id)
         group by u.day
      ) t on t.day = today - i;
    result := result || jsonb_build_object('daily', daily);
  end if;

  -- Public traffic requesting anonymous limits must never query the account directory.
  -- A member's own history similarly needs no catalogue-wide subscription counts.
  if op <> 'history' and new_id is distinct from 'anon' then
    select jsonb_object_agg(n.plan_id, n.members) into member_counts from (
      select m.plan_id, count(*) as members from bird.member_plan_ids m
       where new_id is null or m.plan_id = new_id group by m.plan_id
    ) n;
  end if;
  select jsonb_agg(jsonb_build_object(
           'id', s.id, 'name', s.name, 'tier', s.tier, 'price_cents', s.price_cents, 'access', s.access,
           'messages', coalesce(s.messages,(p->'defaults'->s.tier->>'messages')::integer),
           'agent', coalesce(s.agent,(p->'defaults'->s.tier->>'agent')::integer),
           'version', s.version, 'status', s.status, 'members', coalesce(member_counts->s.id, '0'::jsonb)
         ) order by case s.id when 'anon' then 0 when 'free' then 1 when 'pro' then 2 else 3 end, s.id) into plans
    from bird.subscription_plans s
   where new_id is null or s.id = new_id;
  if op = 'list' then
    return result || jsonb_build_object('plans', plans, 'today', (daily->29) - 'day');
  elsif op = 'history' then
    return result || jsonb_build_object('plan', (plans->0) - 'members');
  end if;
  return result || jsonb_build_object('plan', plans->0);
exception
  when data_exception or check_violation then return invalid;
  when foreign_key_violation then return missing;
end;
$$;

-- Preserve the existing admin tier RPC. Explicit free/pro changes replace any custom assignment.
create or replace function public.bird_admin_set_tier(uid uuid, t text)
returns jsonb language plpgsql security definer set search_path = ''
as $$
begin
  if t is null or t not in ('free','pro') then raise exception 'bad tier'; end if;
  perform pg_advisory_xact_lock(hashtextextended('bird_subscription:' || uid::text, 0));
  if not exists (select 1 from auth.users where id = uid and deleted_at is null) then
    return jsonb_build_object('ok', false, 'code', 'unknown_user');
  end if;
  insert into bird.profiles (id,tier) values (uid,t)
    on conflict (id) do update set tier = excluded.tier;
  delete from bird.member_subscriptions where user_id = uid;
  return jsonb_build_object('ok', true, 'tier', t);
end;
$$;

-- Keep the existing signature, daily retention, cap semantics and refund behavior of 0003.
create or replace function public.bird_usage(uid uuid, d date, dm integer, da integer, cap_m integer, cap_a integer)
returns jsonb language plpgsql security definer set search_path = ''
as $$
declare
  m integer;
  a integer;
  plan bird.subscription_plans;
  reason text;
begin
  if uid is null or d is null or dm is null or da is null or dm not between -5 and 5 or da not between -5 and 5 then
    raise exception 'bad usage';
  end if;
  perform pg_advisory_xact_lock(hashtextextended('bird_subscription:' || uid::text, 0));
  select s.* into strict plan from bird.member_plan_ids r
    join bird.subscription_plans s on s.id = r.plan_id where r.user_id = uid for share of s;
  plan.messages := coalesce(plan.messages, cap_m, 0);
  plan.agent := coalesce(plan.agent, cap_a, 0);

  delete from bird.usage_daily
   where (user_id, day) in (select user_id, day from bird.usage_daily where day < d - 35 limit 200 for update skip locked);
  insert into bird.usage_daily (user_id, day) values (uid, d) on conflict (user_id, day) do nothing;
  select messages, agent into strict m, a from bird.usage_daily where user_id = uid and day = d for update;
  if dm > 0 and plan.messages > 0 and m::bigint + dm > plan.messages then
    reason := 'messages';
  elsif da > 0 and plan.agent > 0 and a::bigint + da > plan.agent then
    reason := 'agent';
  elsif dm <> 0 or da <> 0 then
    update bird.usage_daily set messages = greatest(0, messages + dm), agent = greatest(0, agent + da)
      where user_id = uid and day = d returning messages, agent into m, a;
  end if;
  return jsonb_build_object('m',m,'a',a,'ok',reason is null,'scope',reason,
           'plan',jsonb_build_object('id',plan.id,'name',plan.name,'tier',plan.tier,'price_cents',plan.price_cents,
                                     'messages',plan.messages,'agent',plan.agent,'access',plan.access));
end;
$$;

revoke all on function public.bird_subscriptions(text,jsonb) from public, anon, authenticated;
revoke all on function public.bird_admin_set_tier(uuid,text) from public, anon, authenticated;
revoke all on function public.bird_usage(uuid,date,integer,integer,integer,integer) from public, anon, authenticated;
grant execute on function public.bird_subscriptions(text,jsonb) to service_role;
grant execute on function public.bird_admin_set_tier(uuid,text) to service_role;
grant execute on function public.bird_usage(uuid,date,integer,integer,integer,integer) to service_role;
