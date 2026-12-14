-- Existing snapshots stay immutable and old balances are never converted here.
-- Append a private draft: previous "credits" were token bundles, NOT euros.
alter table bird.cloud_prices add column if not exists models jsonb;
-- Keep old four-plan revisions readable while adding Max to new revisions only.
alter table bird.cloud_prices drop constraint if exists cloud_prices_plans_check,
    add constraint cloud_prices_plans_check check (
   jsonb_typeof(plans) = 'array' and jsonb_array_length(plans) = case when models is null then 4 else 5 end);
insert into bird.cloud_prices(version, published, input_micros, output_micros, topup_cents, plans, models)
select version+1, false, input_micros, output_micros, topup_cents,
  (select jsonb_agg((item-'credits') || jsonb_build_object('credit_cents',
      greatest(1, least(10000000, floor((item->>'credits')::numeric *
        (4000 * input_micros + 1000 * output_micros) / 10000000000)))) order by ord)
    from jsonb_array_elements(plans) with ordinality as bundle(item,ord))
      || '[{"id":"max","price_cents":10000,"credit_cents":8000,"months":1}]'::jsonb,
  jsonb_build_array(
    '{"id":"bird-factory","label":"Bird Factory","min_plan":"free","enabled":true,
       "input_micros":360000,"output_micros":2160000,"cost_input_micros":60000,"cost_output_micros":360000,
       "cached_input_micros":18000,"cost_cached_input_micros":3000}'::jsonb,
    jsonb_build_object('id','bird35','label','Bird Full','min_plan','essential','enabled',true,
      'input_micros',input_micros,'output_micros',output_micros,
      'cost_input_micros',60000,'cost_output_micros',360000),
    '{"id":"gpt-oss-120b","label":"GPT-OSS 120B","min_plan":"plus","enabled":true,"input_micros":540000,
      "output_micros":3240000,"cost_input_micros":37000,"cost_output_micros":170000}'::jsonb,
    '{"id": "deepseek-v41-flash", "label": "DeepSeek V4.1 Flash", "min_plan": "plus", "enabled": true,
      "input_micros": 900000, "output_micros": 3600000, "cost_input_micros": 150000,
      "cost_output_micros": 600000, "cached_input_micros": 18000, "cost_cached_input_micros": 3000}'::jsonb,
    '{"id": "qwen3-coder", "label": "Qwen3 Coder", "min_plan": "pro", "enabled": true,
      "input_micros": 1800000, "output_micros": 6000000, "cost_input_micros": 300000,
      "cost_output_micros": 1000000, "cached_input_micros": 600000, "cost_cached_input_micros": 100000}'::jsonb,
    '{"id": "qwen3-vl", "label": "Qwen3 VL", "min_plan": "pro", "enabled": true,
      "input_micros": 1200000, "output_micros": 5280000, "cost_input_micros": 200000,
      "cost_output_micros": 880000, "cached_input_micros": 660000, "cost_cached_input_micros": 110000}'::jsonb,
    '{"id": "deepseek-v4-pro", "label": "DeepSeek V4 Pro", "min_plan": "max", "enabled": true,
      "input_micros": 7800000, "output_micros": 15600000, "cost_input_micros": 1300000,
      "cost_output_micros": 2600000, "cached_input_micros": 600000, "cost_cached_input_micros": 100000}'::jsonb,
    '{"id": "mimo-v26-pro", "label": "MiMo V2.6 Pro", "min_plan": "max", "enabled": true,
      "input_micros": 2322000, "output_micros": 4698000, "cost_input_micros": 387000,
      "cost_output_micros": 783000, "cached_input_micros": 19440, "cost_cached_input_micros": 3240}'::jsonb)
from bird.cloud_prices where models is null and not exists(select 1 from bird.cloud_prices where models is not null)
order by version desc limit 1 on conflict do nothing;

create or replace function public.bird_cloud_pricing(op text, p jsonb)
returns jsonb language plpgsql security definer set search_path = ''
as $$
declare
  price bird.cloud_prices;
  invalid constant jsonb := '{"ok":false,"code":"invalid"}';
  conflict constant jsonb := '{"ok":false,"code":"conflict"}';
  ids constant text[] := array['free','essential','plus','pro','max'];
  name text;
  item jsonb;
  base jsonb;
  seen text[] := array[]::text[];
  labels text[] := array[]::text[];
begin
  if op is null or op not in ('read','public','save') or jsonb_typeof(p) is distinct from 'object'
    or (op <> 'save' and p <> '{}'::jsonb) then return invalid; end if;
  select * into strict price from bird.cloud_prices order by version desc limit 1;
  if op = 'public' and not price.published then
    return '{"ok":true,"pricing":null}'::jsonb;
  end if;
  if op = 'save' then
    if p - array['version','published','models','topup_cents','plans'] <> '{}'::jsonb
       or jsonb_typeof(p->'published') is distinct from 'boolean'
       or jsonb_typeof(p->'plans') is distinct from 'array'
       or jsonb_typeof(p->'models') is distinct from 'array' then return invalid; end if;
    foreach name in array array['version','topup_cents'] loop
      if jsonb_typeof(p->name) is distinct from 'number' or (p->>name) !~ '^[1-9][0-9]{0,9}$'
        then return invalid; end if;
    end loop;
    if price.version <> (p->>'version')::integer then return conflict; end if;
    if jsonb_array_length(p->'models') not between 1 and 32 or jsonb_array_length(p->'plans') <> 5
      then return invalid; end if;
    for item in select value from jsonb_array_elements(p->'models') loop
      if jsonb_typeof(item) is distinct from 'object' then return invalid; end if;
      if item - array['id','label','enabled','min_plan','input_micros','output_micros','cost_input_micros','cost_output_micros',
                      'cached_input_micros','cost_cached_input_micros']
            <> '{}'::jsonb
         or (item ? 'min_plan' and coalesce(item->>'min_plan','') <> all(ids))
         or jsonb_typeof(item->'enabled') is distinct from 'boolean'
         or jsonb_typeof(item->'id') is distinct from 'string' or (item->>'id') !~ '^[a-z][a-z0-9-]{0,47}$'
         or jsonb_typeof(item->'label') is distinct from 'string' or length(item->>'label') not between 1 and 48
         or (item->>'label') ~ '[[:cntrl:]<>]' or trim(item->>'label') <> item->>'label'
         or (item->>'id') = any(seen) or lower(item->>'label') = any(labels)
         then return invalid; end if;
      foreach name in array array['input_micros','output_micros','cost_input_micros','cost_output_micros'] loop
        if jsonb_typeof(item->name) is distinct from 'number' or (item->>name) !~ '^[1-9][0-9]{0,11}$'
            or (item->>name)::bigint > 100000000000 then return invalid; end if;
      end loop;
      if item ? 'cached_input_micros' or item ? 'cost_cached_input_micros' then
        foreach name in array array['cached_input_micros','cost_cached_input_micros'] loop
          if jsonb_typeof(item->name) is distinct from 'number' or (item->>name) !~ '^[1-9][0-9]{0,11}$'
              or (item->>name)::bigint > (item->>replace(name,'cached_',''))::bigint then return invalid; end if;
        end loop;
      end if;
      seen := array_append(seen,item->>'id');
      labels := array_append(labels,lower(item->>'label'));
      if item->>'id' = 'bird35' and item->'enabled' = 'true'::jsonb then base := item; end if;
    end loop;
    if base is null then return invalid; end if;
    for i in 1..5 loop
      item := p->'plans'->(i-1);
      if jsonb_typeof(item) is distinct from 'object' then return invalid; end if;
      if item - array['id','price_cents','months','credit_cents'] <> '{}'::jsonb
        or item->>'id' is distinct from ids[i]
        or item->'months' is distinct from to_jsonb(case when i=2 then 12 else 1 end)
        or jsonb_typeof(item->'price_cents') is distinct from 'number'
        or jsonb_typeof(item->'credit_cents') is distinct from 'number'
        or item->>'price_cents' !~ '^[0-9]+$' or item->>'credit_cents' !~ '^[0-9]+$'
        or (item->>'price_cents')::integer not between 0 and 10000000
        or ((item->>'price_cents')::integer = 0) <> (i = 1)
        or (item->>'credit_cents')::integer not between 1 and 10000000
        then return invalid; end if;
    end loop;
    -- The primary key also arbitrates concurrent writers. Mirror the base columns for historical queries.
    insert into bird.cloud_prices(version,published,input_micros,output_micros,topup_cents,plans,models)
    values (price.version+1, (p->>'published')::boolean, (base->>'input_micros')::bigint,
            (base->>'output_micros')::bigint, (p->>'topup_cents')::integer, p->'plans', p->'models')
    on conflict (version) do nothing returning * into price;
    if not found then return conflict; end if;
  end if;
  return jsonb_build_object('ok',true,'pricing',to_jsonb(price)-array['changed_at','input_micros','output_micros']);
exception when check_violation or invalid_text_representation or numeric_value_out_of_range then
  return invalid;
end;
$$;
revoke all on function public.bird_cloud_pricing(text,jsonb) from public, anon, authenticated;
grant execute on function public.bird_cloud_pricing(text,jsonb) to service_role;
