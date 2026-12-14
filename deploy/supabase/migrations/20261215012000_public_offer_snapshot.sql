-- One server-side read for the published price book and the rights of its five standard offers.
-- No members, assignments, usage, daily counters or custom plans belong in this projection.
create or replace function public.bird_offer_snapshot()
returns jsonb language sql stable security definer set search_path = ''
as $$
  -- The existing pricing RPC is VOLATILE (it also supports writes). Its inner SELECT can
  -- see a concurrent publication newer than our snapshot. Never pair that with older rights.
  with book as materialized (
    select public.bird_cloud_pricing('public', '{}'::jsonb) as result
  ), offers as (
    select jsonb_agg(jsonb_build_object(
      'id', p.id, 'name', p.name, 'tier', p.tier, 'status', p.status,
      'price_cents', p.price_cents, 'access', p.access
    ) order by allowed.position) as items
    from unnest(array['free','essential','plus','pro','max']) with ordinality as allowed(id, position)
    join bird.subscription_plans p on p.id = allowed.id and p.status = 'active'
  )
  select case when result #> '{pricing,version}' is distinct from (
      select case when published then to_jsonb(version) end
      from bird.cloud_prices order by version desc limit 1
    ) then '{"ok":false,"code":"conflict"}'::jsonb
    else result || jsonb_build_object('offers', coalesce(items, '[]'::jsonb))
  end from book cross join offers;
$$;
revoke all on function public.bird_offer_snapshot() from public, anon, authenticated;
grant execute on function public.bird_offer_snapshot() to service_role;
