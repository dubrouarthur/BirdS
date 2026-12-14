-- Opt-in, observational only. No prompts, access tokens, IPs, API wallets or quota edits.
create table if not exists bird.cloud_usage (
  uid uuid not null references auth.users(id) on delete cascade,
  ref uuid not null,
  started_at timestamptz not null,
  version integer not null references bird.cloud_prices(version),
  model_id text not null check (model_id ~ '^[a-z][a-z0-9-]{0,47}$'),
  prompt_tokens bigint check (prompt_tokens between 0 and 9007199254740991),
  completion_tokens bigint check (completion_tokens between 0 and 9007199254740991),
  cached_tokens bigint check (cached_tokens between 0 and prompt_tokens),
  images integer not null default 0 check (images between 0 and 10000),
  image_unknown integer not null default 0 check (image_unknown between 0 and images),
  image_cost_micros bigint not null default 0 check (image_cost_micros between 0 and 10000000000),
  image_amount_micros bigint not null default 0 check (image_amount_micros >= 0),
  amount_picos numeric(30,0) check (amount_picos >= 0),
  check ((prompt_tokens is null) = (completion_tokens is null)
      and (prompt_tokens is null) = (amount_picos is null)),
  primary key (uid, ref)
);
create index if not exists cloud_usage_month on bird.cloud_usage(started_at);
create index if not exists cloud_usage_member_month on bird.cloud_usage(uid, started_at);
alter table bird.cloud_usage enable row level security;
revoke all on bird.cloud_usage from public, anon, authenticated, service_role;

create or replace function public.bird_cloud_usage(op text, p jsonb)
returns jsonb language plpgsql security definer set search_path = ''
as $$
declare
  invalid constant jsonb := '{"ok":false,"code":"invalid"}';
  month_start timestamptz := date_trunc('month', now() at time zone 'UTC') at time zone 'UTC';
  price bird.cloud_prices;
  owner_id uuid;
  request_id uuid;
  admitted timestamptz;
  route text;
  rate jsonb;
  tin bigint;
  tout bigint;
  amount numeric;
  cached bigint;
  img integer := 0;
  unknown_count integer := 0;
  image_cost bigint := 0;
  part text;
  plan_key text;
  allocation numeric;
  spent numeric;
  partial_usage boolean;
  requested uuid[];
  old bird.cloud_usage;
  totals jsonb;
begin
  if jsonb_typeof(p) is distinct from 'object' then return invalid; end if;
  if p ? 'uid' then
    owner_id := (p->>'uid')::uuid;
    if owner_id is null then return invalid; end if;
  end if;
  if op = 'members' then
    -- One bounded read per admin page. Bind the allowance and receipts in the same
    -- snapshot, and never send a member's activity in a different member's row.
    if p - 'uids' <> '{}'::jsonb or jsonb_typeof(p->'uids') is distinct from 'array' then return invalid; end if;
    if jsonb_array_length(p->'uids') not between 1 and 50 then return invalid; end if;
    select array_agg(distinct value::uuid) into requested from jsonb_array_elements_text(p->'uids');
    if array_position(requested,null) is not null or cardinality(requested) <> jsonb_array_length(p->'uids')
      then return invalid; end if;
    with book as (
      select published, plans from bird.cloud_prices order by version desc limit 1
    ), members as (
      select m.user_id, m.plan_id, (item->>'credit_cents')::bigint * 10000 as included
        from bird.member_plan_ids m join book b on b.published
        cross join lateral jsonb_array_elements(b.plans) item
        where m.user_id=any(requested) and item->>'id'=m.plan_id
    ), costs as (
      select uid, model_id,
        count(amount_picos) filter (where image_unknown=0) as measured,
        count(*) filter (where amount_picos is null or image_unknown>0) as missing,
        sum(images) as outputs, sum(image_unknown) as unknowns, sum(image_amount_micros) as image_amount,
        coalesce(sum(prompt_tokens),0) as prompts, coalesce(sum(completion_tokens),0) as completions,
        sum(coalesce(amount_picos,0)+image_amount_micros::numeric*1000000) as picos
      from bird.cloud_usage where uid = any(requested)
        and started_at >= month_start and started_at < (month_start at time zone 'UTC' + interval '1 month') at time zone 'UTC'
      group by uid, model_id
    ), balances as (
      select m.user_id, m.plan_id, m.included, coalesce(ceil(sum(c.picos)/1000000),0) as used,
        coalesce(bool_or(c.missing>0),false) as partial,
        case when cardinality(requested)=1 then jsonb_build_object(
          'images',coalesce(sum(c.outputs),0),'image_unknown',coalesce(sum(c.unknowns),0),
          'image_amount_micros',coalesce(sum(c.image_amount),0),
          'models',coalesce(jsonb_agg(jsonb_build_object('id',c.model_id,'measured',c.measured,'incomplete',c.missing,
            'prompt_tokens',c.prompts,'completion_tokens',c.completions,'amount_micros',round(c.picos/1000000))
            order by c.model_id) filter (where c.model_id is not null),'[]'::jsonb))
        else '{}'::jsonb end as breakdown
      from members m left join costs c on c.uid=m.user_id group by m.user_id, m.plan_id, m.included
    )
    select coalesce(jsonb_object_agg(user_id,jsonb_build_object(
      'month',to_char(month_start at time zone 'UTC','YYYY-MM'),'plan_id',plan_id,'included_micros',included,
      'amount_micros',used,'remaining_micros',greatest(0,included-used),'incomplete',partial) || breakdown),'{}'::jsonb)
      into totals from balances;
    return jsonb_build_object('ok',true,'members',totals);
  end if;
  if op = 'offer' then
    -- Server-only read. An unknown, unassigned custom plan never defaults to a paid package.
    if owner_id is null or p - 'uid' <> '{}'::jsonb then return invalid; end if;
    select m.plan_id into plan_key from bird.member_plan_ids m where m.user_id=owner_id;
    select * into price from bird.cloud_prices order by version desc limit 1;
    if price.published and plan_key is not null then
      select (item->>'credit_cents')::numeric * 10000000000 into allocation
        from jsonb_array_elements(price.plans) as item where item->>'id'=plan_key;
    end if;
    if allocation is null then return '{"ok":true,"offer":null}'; end if;
    select coalesce(sum(coalesce(amount_picos,0)+image_amount_micros::numeric*1000000),0),
           coalesce(bool_or(amount_picos is null or image_unknown > 0), false) into spent, partial_usage
      from bird.cloud_usage where uid = owner_id
      and started_at >= month_start and started_at < (month_start at time zone 'UTC' + interval '1 month') at time zone 'UTC';
    return jsonb_build_object('ok',true,'offer',jsonb_build_object(
      'plan_id',plan_key,'month',to_char(month_start at time zone 'UTC','YYYY-MM'),
      'incomplete',partial_usage, 'pricing',to_jsonb(price)-array['changed_at','input_micros','output_micros'],
      'remaining_micros',floor(greatest(0,allocation-spent)/1000000),
      'included_micros',floor(allocation/1000000)));
  end if;
  if op = 'month' then
    if p - 'uid' <> '{}'::jsonb then return invalid; end if;
    with costs as (
      select model_id, count(amount_picos) filter (where image_unknown=0) as measured,
        count(*) filter (where amount_picos is null or image_unknown>0) as incomplete,
        sum(images) as image_count, sum(image_unknown) as missing_images, sum(image_amount_micros) as image_amount,
        coalesce(sum(prompt_tokens),0) as prompts, coalesce(sum(completion_tokens),0) as completions,
        coalesce(sum(coalesce(amount_picos,0)+image_amount_micros::numeric*1000000),0) as picos
      from bird.cloud_usage
      where started_at >= month_start and started_at < (month_start at time zone 'UTC' + interval '1 month') at time zone 'UTC'
        and (owner_id is null or uid = owner_id)
      group by model_id
    )
    select jsonb_build_object('month',to_char(month_start at time zone 'UTC','YYYY-MM'),
       'amount_micros',round(coalesce(sum(picos),0)/1000000),
       'images',coalesce(sum(image_count),0),'image_unknown',coalesce(sum(missing_images),0),
       'image_amount_micros',coalesce(sum(image_amount),0),
       'models',coalesce(jsonb_agg(jsonb_build_object('id',model_id,'measured',measured,'incomplete',incomplete,
         'prompt_tokens',prompts,'completion_tokens',completions,'amount_micros',round(picos/1000000))
         order by model_id),'[]'::jsonb))
      into totals from costs;
    return jsonb_build_object('ok',true,'usage',totals);
  end if;
  if op is distinct from 'record' or owner_id is null or
     p - array['uid','ref','started_at','model_id','prompt_tokens','completion_tokens','cached_tokens','images','image_unknown','image_cost_micros'] <> '{}'::jsonb
     or jsonb_typeof(p->'model_id') is distinct from 'string' or (p->>'model_id') !~ '^[a-z][a-z0-9-]{0,47}$'
     or jsonb_typeof(p->'started_at') is distinct from 'string'
     or jsonb_typeof(p->'ref') is distinct from 'string' then return invalid; end if;
  route := p->>'model_id';
  admitted := (p->>'started_at')::timestamptz;
  request_id := (p->>'ref')::uuid;
  if admitted < now()-interval '2 days' or admitted > now()+interval '1 minute' then return invalid; end if;
  if p ? 'prompt_tokens' or p ? 'completion_tokens' then
    if jsonb_typeof(p->'prompt_tokens') is distinct from 'number'
       or jsonb_typeof(p->'completion_tokens') is distinct from 'number'
       or (p->>'prompt_tokens') !~ '^[0-9]{1,16}$' or (p->>'completion_tokens') !~ '^[0-9]{1,16}$'
       then return invalid; end if;
    tin := (p->>'prompt_tokens')::bigint;
    tout := (p->>'completion_tokens')::bigint;
  end if;
  if p ? 'cached_tokens' then
    if tin is null or jsonb_typeof(p->'cached_tokens') is distinct from 'number'
       or (p->>'cached_tokens') !~ '^[0-9]{1,16}$' then return invalid; end if;
    cached := (p->>'cached_tokens')::bigint;
    if cached > tin then return invalid; end if;
  end if;
  if p ?| array['images','image_unknown','image_cost_micros'] then
    foreach part in array array['images','image_unknown','image_cost_micros'] loop
      if jsonb_typeof(p->part) is distinct from 'number' or (p->>part) !~ '^[0-9]{1,11}$' then return invalid; end if;
    end loop;
    img := (p->>'images')::integer;
    unknown_count := (p->>'image_unknown')::integer;
    image_cost := (p->>'image_cost_micros')::bigint;
    if img < 1 or ((img = unknown_count) <> (image_cost = 0)) then return invalid; end if;
  end if;
  -- The latest snapshot at admission wins even when the answer crosses a tariff or month boundary.
  select * into price from bird.cloud_prices where changed_at <= admitted order by version desc limit 1;
  if not found or not price.published or price.models is null then
    return '{"ok":true,"recorded":false,"reason":"unpublished"}';
  end if;
  select item into rate from jsonb_array_elements(price.models) as item
    where item->>'id'=route and item->'enabled'='true'::jsonb;
  if rate is null then
    tin := null;
    tout := null;
    cached := null;
  end if;
  amount := (tin::numeric - coalesce(cached,0)) * (rate->>'input_micros')::numeric
          + coalesce(cached,0)::numeric * coalesce(rate->>'cached_input_micros',rate->>'input_micros')::numeric
          + tout::numeric * (rate->>'output_micros')::numeric;
  insert into bird.cloud_usage(uid,ref,started_at,version,model_id,prompt_tokens,completion_tokens,cached_tokens,amount_picos,
    images,image_unknown,image_cost_micros,image_amount_micros)
    -- Same 1:1 USD assumption and 6x retail coefficient as the base quote.
    -- Persist the estimate, never recalculate a past image at a newer rate.
    values(owner_id,request_id,admitted,price.version,route,tin,tout,cached,amount,img,unknown_count,image_cost,6*image_cost)
    on conflict(uid,ref) do nothing;
  if found then return '{"ok":true,"recorded":true}'; end if;
  select * into strict old from bird.cloud_usage where uid = owner_id and ref = request_id;
  if (old.model_id,old.started_at,old.prompt_tokens,old.completion_tokens,old.cached_tokens,
      old.images,old.image_unknown,old.image_cost_micros) is distinct from
     (route,admitted,tin,tout,cached,img,unknown_count,image_cost) then return '{"ok":false,"code":"conflict"}'; end if;
  return '{"ok":true,"recorded":false,"reason":"duplicate"}';
exception when check_violation or invalid_text_representation or numeric_value_out_of_range
  or invalid_datetime_format or datetime_field_overflow or foreign_key_violation then
  return invalid;
end;
$$;
revoke all on function public.bird_cloud_usage(text,jsonb) from public, anon, authenticated;
grant execute on function public.bird_cloud_usage(text,jsonb) to service_role;
