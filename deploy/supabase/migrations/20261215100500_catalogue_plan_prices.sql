-- A published BirdCloud book is the price authority for standard offers.
-- Install forward-only hooks: no catalogue, contract, account or plan is edited here.
-- Both existing save RPCs catch check_violation and roll back their whole operation.
create function bird.apply_published_plan_prices() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  if new.models is null or new.version<>(select max(version) from bird.cloud_prices) then
    return null;
  end if;
  -- Serialize with activation/creation of a missing plan as well as existing rows.
  -- Never wait on a competing admin that may already hold a subscription row lock.
  if not pg_try_advisory_xact_lock(hashtextextended('bird_standard_plan_prices',0)) then
    raise check_violation using message='Concurrent plan price change';
  end if;

  update bird.subscription_plans p
     set price_cents=(item->>'price_cents')::integer, version=p.version+1
    from jsonb_array_elements(new.plans) item
   where p.id=item->>'id' and p.id in ('free','essential','plus','pro','max')
     and p.status='active' and p.price_cents is distinct from (item->>'price_cents')::integer;
  return null;
end;
$$;
revoke all on function bird.apply_published_plan_prices() from public,anon,authenticated,service_role;
-- AFTER INSERT is essential: a conflicting ON CONFLICT DO NOTHING must have no side effects.
create trigger bird_apply_plan_prices after insert or update of published,plans on bird.cloud_prices
  for each row when (new.published) execute function bird.apply_published_plan_prices();

create function bird.check_published_plan_price() returns trigger
language plpgsql security definer set search_path = '' as $$
declare
  published_price integer;
begin
  if new.status<>'active' or new.id not in ('free','essential','plus','pro','max') then return new; end if;
  if tg_op='UPDATE' and old.status=new.status and old.price_cents is not distinct from new.price_cents then
    return new;
  end if;
  if not pg_try_advisory_xact_lock(hashtextextended('bird_standard_plan_prices',0)) then
    raise check_violation using message='Concurrent plan price change';
  end if;
  select (item->>'price_cents')::integer into published_price
    from (select published,plans,models from bird.cloud_prices order by version desc limit 1) b
    cross join lateral jsonb_array_elements(b.plans) item
   where b.published and b.models is not null and item->>'id'=new.id;
  if found and new.price_cents is distinct from published_price then
    raise check_violation using message='Edit a published standard price in the catalogue';
  end if;
  return new;
end;
$$;
revoke all on function bird.check_published_plan_price() from public,anon,authenticated,service_role;
create trigger bird_check_plan_price before insert or update of price_cents,status on bird.subscription_plans
  for each row execute function bird.check_published_plan_price();
