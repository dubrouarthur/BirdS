-- Prototype for a DISPOSABLE database after 20261214201000. Apply in one transaction.
-- No automatic migration, application hook, payment, account change or daily quota change.
-- One server-generated (uid, ref) per operation. Fixed, non-renewable 15-minute lease.
-- Only a newly granted hold permits starting work. A replay identifies the same operation,
-- never a second dispatch. Terminal rows prevent reusing a reference after a lost reply.
--
-- Limits before integration:
-- * All writers must use this protocol. The observation-only 'record' RPC does not take
--   this lock, and existing 'offer' and monthly reports show settled usage only.
-- * A trusted server must enforce model, image and provider caps BEFORE dispatch. This
--   ledger cannot stop an upstream job. Overruns, incomplete measurements and late
--   receipts require reconciliation. Never release a job whose outcome is uncertain.
-- * No renewal, stale-job worker or retention policy here. Expiry is lazy on the next
--   account operation. Rejected requests create no row. Use short READ COMMITTED RPCs.
-- * Already accepted holds keep the admission month and price after plan changes.
--   Revalidate independent entitlements on the server. No proration or carry-over.

create table if not exists bird.cloud_reservations (
  uid uuid not null references auth.users(id) on delete cascade,
  ref uuid not null,
  started_at timestamptz not null,
  expires_at timestamptz not null check (expires_at = started_at + interval '15 minutes'),
  plan_id text not null,
  version integer not null references bird.cloud_prices(version),
  model_id text not null,
  max_micros bigint not null check (max_micros between 1 and 100000000000),
  state text not null check (state in ('held','released','expired','settled')),
  -- Only validated numeric usage fields, retained for exact replay comparison.
  receipt jsonb,
  check ((state = 'settled') = (receipt is not null)),
  primary key (uid, ref)
);
create index if not exists cloud_reservations_pending on bird.cloud_reservations(uid, expires_at)
  where state='held';
alter table bird.cloud_reservations enable row level security;
revoke all on bird.cloud_reservations from public, anon, authenticated, service_role;

create or replace function public.bird_cloud_reservation(op text, p jsonb)
returns jsonb language plpgsql security definer set search_path = ''
as $$
declare
  invalid constant jsonb := '{"ok":false,"code":"invalid"}';
  conflict constant jsonb := '{"ok":false,"code":"conflict"}';
  owner_id uuid;
  request_id uuid;
  at_lock timestamptz;
  month_start timestamptz;
  held bird.cloud_reservations;
  existing boolean;
  replay boolean := false;
  offer jsonb;
  plan_key text;
  rate jsonb;
  plan_order text[];
  pending numeric;
  result jsonb;
  usage_row bird.cloud_usage;
begin
  if op is null or op not in ('hold','release','settle','status')
     or jsonb_typeof(p) is distinct from 'object'
     or jsonb_typeof(p->'uid') is distinct from 'string'
     or jsonb_typeof(p->'ref') is distinct from 'string' then return invalid; end if;
  owner_id := (p->>'uid')::uuid;
  request_id := (p->>'ref')::uuid;
  if op='hold' then
    if p - array['uid','ref','model_id','version','max_micros'] <> '{}'::jsonb
       or jsonb_typeof(p->'model_id') is distinct from 'string'
       or p->>'model_id' !~ '^[a-z][a-z0-9-]{0,47}$'
       or jsonb_typeof(p->'version') is distinct from 'number' or p->>'version' !~ '^[1-9][0-9]{0,9}$'
       or jsonb_typeof(p->'max_micros') is distinct from 'number' or p->>'max_micros' !~ '^[1-9][0-9]{0,11}$'
       or (p->>'max_micros')::bigint > 100000000000 then return invalid; end if;
  elsif op='settle' then
    if p - array['uid','ref','receipt'] <> '{}'::jsonb or jsonb_typeof(p->'receipt') is distinct from 'object'
       or (p->'receipt') - array['prompt_tokens','completion_tokens','cached_tokens','images','image_unknown',
                               'image_cost_micros','image_amount_micros'] <> '{}'::jsonb then return invalid; end if;
  elsif p - array['uid','ref'] <> '{}'::jsonb then return invalid;
  end if;

  -- A transaction snapshot taken before waiting on a different worker would be stale.
  if current_setting('transaction_isolation') <> 'read committed' then
    return '{"ok":false,"code":"isolation"}';
  end if;
  perform pg_advisory_xact_lock(hashtextextended('bird:cloud:hold:' || owner_id::text, 0));
  at_lock := clock_timestamp();
  month_start := date_trunc('month', at_lock at time zone 'UTC') at time zone 'UTC';
  update bird.cloud_reservations set state='expired'
    where uid=owner_id and state='held' and expires_at<=at_lock;
  select * into held from bird.cloud_reservations where uid=owner_id and ref=request_id;
  existing := found;
  if op='hold' and existing then
    if (held.model_id,held.version,held.max_micros) is distinct from
       (p->>'model_id',(p->>'version')::integer,(p->>'max_micros')::bigint) then return conflict; end if;
    replay := true;
  elsif op='hold' then
    -- 'offer' uses the transaction start month. Retry if the lock crossed midnight UTC
    -- at month-end, rather than spending either month's budget on the wrong side.
    if now() < month_start then return '{"ok":false,"code":"retry"}'; end if;
    if exists (select from bird.cloud_usage where uid=owner_id and ref=request_id) then return conflict; end if;
    offer := public.bird_cloud_usage('offer', jsonb_build_object('uid',owner_id))->'offer';
    plan_key := offer->>'plan_id';
    if plan_key is null or jsonb_typeof(offer->'remaining_micros') is distinct from 'number' then
      return '{"ok":false,"code":"unavailable"}';
    end if;
    if (offer#>>'{pricing,version}')::integer is distinct from (p->>'version')::integer then
      return '{"ok":false,"code":"stale_price"}';
    end if;
    select array_agg(item->>'id' order by n) into plan_order
      from jsonb_array_elements(offer#>'{pricing,plans}') with ordinality as plans(item,n);
    select item into rate from jsonb_array_elements(offer#>'{pricing,models}') as item
      where item->>'id'=p->>'model_id' and item->'enabled'='true'::jsonb
        and case when item ? 'plan_ids' then (item->'plan_ids') ? plan_key
                 else array_position(plan_order,plan_key) >= array_position(plan_order,coalesce(item->>'min_plan','free')) end;
    if rate is null then return '{"ok":false,"code":"forbidden"}'; end if;
    if offer->'incomplete' is distinct from 'false'::jsonb then return '{"ok":false,"code":"incomplete"}'; end if;
    select coalesce(sum(max_micros),0) into pending from bird.cloud_reservations
      where uid=owner_id and state='held' and started_at>=month_start
        and started_at < (month_start at time zone 'UTC' + interval '1 month') at time zone 'UTC';
    -- 'offer' floors the remainder once, after summing all text and image amounts.
    if pending + (p->>'max_micros')::bigint > (offer->>'remaining_micros')::bigint then
      return '{"ok":false,"code":"insufficient"}';
    end if;
    insert into bird.cloud_reservations(uid,ref,started_at,expires_at,plan_id,version,model_id,max_micros,state)
      values(owner_id,request_id,at_lock,at_lock + interval '15 minutes',plan_key,
             (p->>'version')::integer,p->>'model_id',(p->>'max_micros')::bigint,'held') returning * into held;
  elsif not existing then
    return '{"ok":false,"code":"not_found"}';
  elsif op='release' and held.state='released' then
    replay := true;
  elsif op='settle' and held.state='settled' and held.receipt=p->'receipt' then
    replay := true;
  elsif op<>'status' and held.state<>'held' then
    return jsonb_build_object('ok',false,'code',case when held.state='expired' then 'expired' else 'conflict' end);
  elsif op='release' then
    update bird.cloud_reservations set state='released' where uid=owner_id and ref=request_id returning * into held;
  elsif op='settle' then
    if held.plan_id='free' and (p->'receipt') ? 'images' then return '{"ok":false,"code":"forbidden"}'; end if;
    -- Use the same price snapshot, cache rules and image validation as the existing
    -- ledger. A failed postcondition must roll back the insert AND keep the hold.
    begin
      result := public.bird_cloud_usage('record', (p->'receipt') || jsonb_build_object(
        'uid',owner_id,'ref',request_id,'started_at',held.started_at,'model_id',held.model_id));
      if result->'recorded' is distinct from 'true'::jsonb then
        if result->>'code'='invalid' then return invalid; end if;
        return conflict;
      end if;
      select * into strict usage_row from bird.cloud_usage where uid=owner_id and ref=request_id;
      if usage_row.version<>held.version then raise sqlstate 'BR001' using message='stale_price'; end if;
      if usage_row.amount_picos is null or usage_row.image_unknown>0 then
        raise sqlstate 'BR001' using message='incomplete';
      end if;
      if usage_row.amount_picos + usage_row.image_amount_micros::numeric*1000000 > held.max_micros::numeric*1000000 then
        raise sqlstate 'BR001' using message='over_limit';
      end if;
      update bird.cloud_reservations set state='settled',receipt=p->'receipt'
        where uid=owner_id and ref=request_id returning * into held;
    exception when sqlstate 'BR001' then
      return jsonb_build_object('ok',false,'code',sqlerrm);
    end;
  end if;
  return jsonb_build_object('ok',true,'state',held.state,'replayed',replay,'ref',held.ref,
      'started_at',held.started_at,'expires_at',held.expires_at,'max_micros',held.max_micros,
      'version',held.version,'model_id',held.model_id);
exception when invalid_text_representation or numeric_value_out_of_range or foreign_key_violation then
  return invalid;
end;
$$;
revoke all on function public.bird_cloud_reservation(text,jsonb) from public, anon, authenticated;
grant execute on function public.bird_cloud_reservation(text,jsonb) to service_role;
