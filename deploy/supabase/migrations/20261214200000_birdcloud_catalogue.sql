-- Validate the model catalogue on future writes only. Existing releases, active
-- prices, and the versions attached to historic usage remain unchanged.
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
  allowed text[];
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
                      'cached_input_micros','cost_cached_input_micros',
                      'plan_ids','provider','remote_model','context','vision']
            <> '{}'::jsonb
         or (item ? 'min_plan' and coalesce(item->>'min_plan','') <> all(ids))
         or jsonb_typeof(item->'enabled') is distinct from 'boolean'
         or jsonb_typeof(item->'id') is distinct from 'string' or (item->>'id') !~ '^[a-z][a-z0-9-]{0,47}$'
         or jsonb_typeof(item->'label') is distinct from 'string' or length(item->>'label') not between 1 and 48
         or (item->>'label') ~ '[[:cntrl:]<>]' or trim(item->>'label') <> item->>'label'
         or (item->>'id') = any(seen) or lower(item->>'label') = any(labels)
         then return invalid; end if;
      -- Only external entries can supply a provider route. Endpoints and credentials
      -- are never catalogue inputs, and neither provider accepts paths or URLs.
      if left(item->>'id',4) = 'ext-' then
        if (item->>'id') collate "C" !~ '^ext-[a-z0-9-]{1,36}$'
           or jsonb_typeof(item->'provider') is distinct from 'string'
           or item->>'provider' not in ('hf','ovh')
           or jsonb_typeof(item->'remote_model') is distinct from 'string'
           or strpos(item->>'remote_model','..') > 0
           or (item->>'provider'='hf' and split_part(item->>'remote_model',':',2) in
                 ('auto','fastest','cheapest','preferred','balanced'))
           or (item->>'label') ~* '^bird[[:space:]]*(35b?|4b?|full|factory)'
           or jsonb_typeof(item->'vision') is distinct from 'boolean'
           or jsonb_typeof(item->'context') is distinct from 'number'
           or (item->>'context') !~ '^[0-9]{4,7}$'
           or (item->>'context')::integer not between 8192 and 1048576
           or not (item ? 'plan_ids') then return invalid; end if;
        if item->>'provider' = 'hf' then
          if (item->>'remote_model') collate "C" !~
              '^[A-Za-z0-9][A-Za-z0-9_.-]{0,95}/[A-Za-z0-9][A-Za-z0-9_.-]{0,95}:[a-z0-9][a-z0-9-]{0,47}$'
              then return invalid; end if;
        elsif (item->>'remote_model') collate "C" !~ '^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$'
          then return invalid; end if;
      elsif item ?| array['provider','remote_model','context','vision'] then
        return invalid;
      end if;
      if item ? 'plan_ids' then
        if item->>'id' in ('bird35','bird-factory') or jsonb_typeof(item->'plan_ids') is distinct from 'array'
          then return invalid; end if;
        if jsonb_array_length(item->'plan_ids') not between 1 and 5 then return invalid; end if;
        -- Intersect in offer order. A shorter result means duplicate or unknown
        -- keys (including non-string entries), even when their first plan is valid.
        allowed := array(select candidate from unnest(ids) with ordinality as offers(candidate,rank)
                         where (item->'plan_ids') ? candidate order by rank);
        if cardinality(allowed) <> jsonb_array_length(item->'plan_ids')
           or item->>'min_plan' is distinct from allowed[1] then return invalid; end if;
      end if;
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
