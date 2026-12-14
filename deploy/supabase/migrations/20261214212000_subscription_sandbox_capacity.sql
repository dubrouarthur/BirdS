-- The subscription RPCs read and replace access as a whole. No user or price changes.
alter table bird.subscription_plans
  drop constraint subscription_plans_access_check,
  add constraint subscription_plans_access_check check (
    jsonb_typeof(access) = 'object'
    and access - array['max_reflexion','chat','agent','files','studio','office','connectors','images','sandbox','sandbox_limit'] = '{}'::jsonb
    and not jsonb_path_exists(access - array['max_reflexion','images','sandbox','sandbox_limit'], 'strict $.* ? (@.type() != "boolean")')
    and (not (access ? 'max_reflexion') or (jsonb_typeof(access->'max_reflexion') = 'string'
         and access->>'max_reflexion' in ('colibri','hirondelle','faucon','chouette','albatros')))
    and (not (access ? 'images') or access->'images' = 'null'::jsonb
         or (jsonb_typeof(access->'images') = 'number' and access->>'images' ~ '^([0-9]{1,3}|1000)$'))
    and (not (access ? 'sandbox') or jsonb_typeof(access->'sandbox') in ('boolean','null'))
    and (not (access ? 'sandbox_limit') or access->'sandbox_limit' = 'null'::jsonb or (
        jsonb_typeof(access->'sandbox_limit') = 'number' and access->>'sandbox_limit' ~ '^([1-9]|10)$'
        and access->'sandbox' is distinct from 'false'::jsonb
        and id not in ('anon','free') and tier <> 'anon' and coalesce(price_cents,0) > 0))
    and (access->'sandbox' is distinct from 'true'::jsonb
         or (id not in ('anon','free') and tier <> 'anon' and coalesce(price_cents,0) > 0))
  );
