-- Workers can retain an earlier tier after a reassignment. Choose the deployment
-- defaults from the live assignment, under the same lock as changes and charges.
create or replace function public.bird_plan_usage(uid uuid, d date, dm integer, da integer, defaults jsonb)
returns jsonb language plpgsql security definer set search_path = ''
as $$
declare
  caps jsonb;
begin
  perform pg_advisory_xact_lock(hashtextextended('bird_subscription:' || uid::text, 0));
  select defaults -> s.tier into strict caps
    from bird.member_plan_ids r
    join bird.subscription_plans s on s.id = r.plan_id
   where r.user_id = uid and s.tier in ('free','pro')
     for share of s;

  -- Missing values must not silently become zero (unlimited).
  if jsonb_typeof(caps->'messages') is distinct from 'number' or (caps->>'messages') !~ '^[0-9]+$'
     or jsonb_typeof(caps->'agent') is distinct from 'number' or (caps->>'agent') !~ '^[0-9]+$' then
    raise exception 'invalid plan usage defaults' using errcode = '22023';
  end if;

  -- bird_usage keeps explicit plan overrides, refunds and the atomic counter update.
  return public.bird_usage(uid, d, dm, da, (caps->>'messages')::integer, (caps->>'agent')::integer);
end;
$$;

revoke all on function public.bird_plan_usage(uuid,date,integer,integer,jsonb) from public, anon, authenticated;
grant execute on function public.bird_plan_usage(uuid,date,integer,integer,jsonb) to service_role;
