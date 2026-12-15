-- A published catalogue is an offer, not an amendment to a subscription.
-- Keep price, cadence and allowance together. The catalogue still controls the
-- live provider list and usage tariffs. No payment, plan change or balance write.
-- Exclude catalogue changes and assignments between the baseline and triggers.
set local lock_timeout='3s';
lock table bird.cloud_prices, bird.profiles, bird.member_subscriptions in share row exclusive mode;

create table bird.initial_subscription_terms (
  plan_id text primary key,
  version integer not null references bird.cloud_prices(version),
  terms jsonb not null
);
create table bird.subscription_terms (
  user_id uuid primary key references auth.users(id) on delete cascade,
  plan_id text not null,
  version integer not null references bird.cloud_prices(version),
  terms jsonb not null,
  assigned_at timestamptz not null default now()
);
alter table bird.initial_subscription_terms enable row level security;
alter table bird.subscription_terms enable row level security;
revoke all on bird.initial_subscription_terms, bird.subscription_terms from public, anon, authenticated, service_role;

-- The previous schema had no individual invoices. Preserve the last confirmed
-- paid offer once per product, without touching any existing account rows.
insert into bird.initial_subscription_terms(plan_id,version,terms)
  select item->>'id', b.version, item
  from (select version, plans from bird.cloud_prices where published order by version desc limit 1) b
    cross join lateral jsonb_array_elements(b.plans) item
  where (item->>'price_cents')::bigint > 0;

-- A fresh installation can receive its first published catalogue after
-- this migration. Fill only missing baselines, never reprice on republication.
create function bird.pin_initial_subscription_terms() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  insert into bird.initial_subscription_terms(plan_id,version,terms)
    select item->>'id',new.version,item
    from jsonb_array_elements(new.plans) item
    where (item->>'price_cents')::bigint > 0
    on conflict(plan_id) do nothing;
  return null;
end;
$$;
revoke all on function bird.pin_initial_subscription_terms() from public,anon,authenticated,service_role;
create trigger bird_pin_initial after insert or update of published on bird.cloud_prices
  for each row when (new.published) execute function bird.pin_initial_subscription_terms();

create function bird.subscription_terms_of(who uuid, product text) returns jsonb
language sql stable set search_path = '' as $$
  select coalesce(
    (select t.terms from bird.subscription_terms t where t.user_id=who and t.plan_id=product),
    (select b.terms from bird.initial_subscription_terms b where b.plan_id=product)
  )
$$;
revoke all on function bird.subscription_terms_of(uuid,text) from public, anon, authenticated, service_role;

-- Track actual transitions, including the legacy Premium tier. An idempotent
-- reassignment is not an upgrade. Neither a catalogue save nor a renewal
-- fires these triggers. Do not retain identifiers for deleted accounts.
create function bird.pin_subscription_terms() returns trigger
language plpgsql security definer set search_path = '' as $$
declare
  who uuid;
  product text;
  chosen jsonb;
  ver integer;
begin
  if tg_table_name='profiles' then
    if tg_op='UPDATE' and old.tier is not distinct from new.tier then return null; end if;
    who:=new.id;
    if exists (select from bird.member_subscriptions m where m.user_id=who) then return null; end if;
  else
    if tg_op='UPDATE' and old.plan_id is not distinct from new.plan_id then return null; end if;
    who:=case when tg_op='DELETE' then old.user_id else new.user_id end;
  end if;
  select plan_id into product from bird.member_plan_ids where user_id=who;
  if product is null or product='free' then
    delete from bird.subscription_terms where user_id=who;
    return null;
  end if;
  select item,b.version into chosen,ver
    from (select version,plans from bird.cloud_prices where published order by version desc limit 1) b
    cross join lateral jsonb_array_elements(b.plans) item where item->>'id'=product;
  if chosen is null then
    -- A custom role without a price in the cloud catalogue has no implicit credits.
    delete from bird.subscription_terms where user_id=who;
    return null;
  end if;
  insert into bird.subscription_terms(user_id,plan_id,version,terms) values(who,product,ver,chosen)
    on conflict(user_id) do update set plan_id=excluded.plan_id,version=excluded.version,
                                      terms=excluded.terms,assigned_at=now();
  return null;
end;
$$;
revoke all on function bird.pin_subscription_terms() from public,anon,authenticated,service_role;
create trigger bird_pin_tier after insert or update of tier on bird.profiles
  for each row execute function bird.pin_subscription_terms();
create trigger bird_pin_plan after insert or update of plan_id or delete on bird.member_subscriptions
  for each row execute function bird.pin_subscription_terms();

-- Patch only the reviewed RPC. No edits to admitted usage, deduplication,
-- monthly cutoffs, model / image prices or grants. Both balances must use
-- the same allocation. Replace the server-only plan in the offer as well,
-- so that account_offer can still check its exact allowance.
do $migration$
declare
  source text;
  digest text;
  target regprocedure := 'public.bird_cloud_usage(text,jsonb)'::regprocedure;
begin
  select pg_get_functiondef(oid), encode(sha256(convert_to(prosrc,'UTF8')),'hex')
    into strict source,digest from pg_proc where oid=target and prosecdef and proconfig=array['search_path=""'];
  if digest <> '1113d9ed3e639c67c2bec62f2ba97ee2bc304796802d5309779dced75c98470c'
     or position('select m.user_id, m.plan_id, (item->>''credit_cents'')' in source)=0
     or position('select (item->>''credit_cents'')::numeric' in source)=0 then
    raise exception 'Unexpected credit accounting function';
  end if;
  source:=replace(source,'select m.user_id, m.plan_id, (item->>''credit_cents'')',
    'select m.user_id, m.plan_id, (coalesce(bird.subscription_terms_of(m.user_id,m.plan_id),item)->>''credit_cents'')');
  source:=replace(source,'select (item->>''credit_cents'')::numeric',
    $patch$select jsonb_agg(case when item->>'id'=plan_key then
          coalesce(bird.subscription_terms_of(owner_id,plan_key),item) else item end order by n)
        into price.plans from jsonb_array_elements(price.plans) with ordinality as a(item,n);
      select (item->>'credit_cents')::numeric$patch$);
  execute source;
end;
$migration$;

-- These call sites present the assigned plan to the member and admin.
-- Leave the public product list and price editor on current catalogue prices.
do $migration$
declare
  source text;
  before_read text:='if op in (''read'',''save'') then';
  before_return text:='if x=''{}'' or receipt->''plan''->>''id'' is distinct from sub.id then return receipt; end if;';
begin
  select pg_get_functiondef(oid) into strict source from pg_proc
    where oid='public.bird_account_access(text,jsonb)'::regprocedure
      and prosecdef and proconfig=array['search_path=""'] and md5(prosrc)='7fdf4aa374c75003a353112930610b78';
  if position(before_read in source)=0 or position(before_return in source)=0 then
    raise exception 'Unexpected access contract';
  end if;
  source:=replace(source,before_read,$patch$sub.price_cents:=coalesce(
    (bird.subscription_terms_of(ident,sub.id)->>'price_cents')::integer, sub.price_cents);
  $patch$ || before_read);
  source:=replace(source,before_return,$patch$if receipt->'plan'->>'id'=sub.id and sub.price_cents is not null then
    receipt:=jsonb_set(receipt,'{plan,price_cents}',to_jsonb(sub.price_cents));
  end if;
  $patch$ || before_return);
  execute source;
end;
$migration$;
