-- BirdCloud estimates are separate from assigned subscription plans and API credits.
-- Keep earlier prices for traceability. The initial proposal is private until published.
create schema if not exists bird;
create table if not exists bird.cloud_prices (
  version integer primary key check (version > 0),
  changed_at timestamptz not null default now(),
  published boolean not null,
  input_micros bigint not null check (input_micros between 1 and 100000000000),
  output_micros bigint not null check (output_micros between 1 and 100000000000),
  topup_cents integer not null check (topup_cents between 1 and 10000000),
  plans jsonb not null check (jsonb_typeof(plans) = 'array' and jsonb_array_length(plans) = 4)
);
alter table bird.cloud_prices enable row level security;
revoke all on bird.cloud_prices from public, anon, authenticated, service_role;
insert into bird.cloud_prices(version, published, input_micros, output_micros, topup_cents, plans)
values (1, false, 360000, 2160000, 500, '[
  {"id":"free",      "price_cents":0,    "months":1,  "credits":20},
  {"id":"essential", "price_cents":100,  "months":12, "credits":120},
  {"id":"plus",      "price_cents":500,  "months":1,  "credits":600},
  {"id":"pro",       "price_cents":1999, "months":1,  "credits":3000}
]'::jsonb) on conflict (version) do nothing;

create or replace function public.bird_cloud_pricing(op text, p jsonb)
returns jsonb language plpgsql security definer set search_path = ''
as $$
declare
  price bird.cloud_prices;
  invalid constant jsonb := '{"ok":false,"code":"invalid"}';
  conflict constant jsonb := '{"ok":false,"code":"conflict"}';
  ids constant text[] := array['free','essential','plus','pro'];
  name text;
  item jsonb;
begin
  if op is null or op not in ('read','public','save') or jsonb_typeof(p) is distinct from 'object'
    or (op <> 'save' and p <> '{}'::jsonb) then return invalid; end if;
  select * into strict price from bird.cloud_prices order by version desc limit 1;
  if op = 'public' and not price.published then
    return '{"ok":true,"pricing":null}'::jsonb;
  end if;
  if op = 'save' then
    if p - array['version','published','input_micros','output_micros','topup_cents','plans'] <> '{}'::jsonb
       or jsonb_typeof(p->'published') is distinct from 'boolean' then return invalid; end if;
    foreach name in array array['version','input_micros','output_micros','topup_cents'] loop
      if jsonb_typeof(p->name) is distinct from 'number' or (p->>name) !~ '^[1-9][0-9]{0,11}$'
        then return invalid; end if;
    end loop;
    if price.version <> (p->>'version')::integer then return conflict; end if;
    if p ? 'plans' then
      if jsonb_typeof(p->'plans') is distinct from 'array' then return invalid; end if;
      if jsonb_array_length(p->'plans') <> 4 then return invalid; end if;
      for i in 1..4 loop
        item := p->'plans'->(i-1);
        if jsonb_typeof(item) is distinct from 'object' then return invalid; end if;
        if item - array['id','price_cents','months','credits'] <> '{}'::jsonb
          or item->>'id' is distinct from ids[i]
          or item->'months' is distinct from to_jsonb(case when i=2 then 12 else 1 end)
          or jsonb_typeof(item->'price_cents') is distinct from 'number'
          or jsonb_typeof(item->'credits') is distinct from 'number'
          or item->>'price_cents' !~ '^[0-9]+$' or item->>'credits' !~ '^[0-9]+$'
          or (item->>'price_cents')::integer not between 0 and 10000000
          or ((item->>'price_cents')::integer = 0) <> (i = 1)
          or (item->>'credits')::integer not between 1 and 1000000
          then return invalid; end if;
      end loop;
    end if;
    -- The primary key also arbitrates concurrent writers that read the same version.
    insert into bird.cloud_prices(version,published,input_micros,output_micros,topup_cents,plans)
    values (price.version+1, (p->>'published')::boolean, (p->>'input_micros')::bigint,
            (p->>'output_micros')::bigint, (p->>'topup_cents')::integer, coalesce(p->'plans',price.plans))
    on conflict (version) do nothing returning * into price;
    if not found then return conflict; end if;
  end if;
  return jsonb_build_object('ok',true,'pricing',to_jsonb(price)-'changed_at');
exception when check_violation or invalid_text_representation or numeric_value_out_of_range then
  return invalid;
end;
$$;
revoke all on function public.bird_cloud_pricing(text,jsonb) from public, anon, authenticated;
grant execute on function public.bird_cloud_pricing(text,jsonb) to service_role;
