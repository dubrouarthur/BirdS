-- Account exceptions are scoped to a confirmed subscription. No user is enrolled by this migration.
create table bird.account_access (
  user_id uuid primary key references auth.users(id) on delete cascade,
  plan_id text not null,
  version integer not null check (version > 0),
  rights jsonb not null check (jsonb_typeof(rights) = 'object')
);
alter table bird.account_access enable row level security;
revoke all on bird.account_access from public, anon, authenticated, service_role;

-- A downgrade followed by an upgrade must not resurrect old grants. Keep the revision for CAS.
create function bird.reset_account_access() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  if tg_table_name = 'profiles' then
    if old.tier is not distinct from new.tier then return null; end if;
    update bird.account_access set rights='{}', version=version+1 where user_id=old.id;
  else
    if tg_op='UPDATE' and old.plan_id=new.plan_id then return null; end if;
    update bird.account_access set rights='{}', version=version+1
      where user_id=case when tg_op='DELETE' then old.user_id else new.user_id end;
  end if;
  return null;
end;
$$;
revoke all on function bird.reset_account_access() from public, anon, authenticated, service_role;
create trigger bird_reset_access_tier after update of tier on bird.profiles
  for each row execute function bird.reset_account_access();
create trigger bird_reset_access_plan after insert or update of plan_id or delete on bird.member_subscriptions
  for each row execute function bird.reset_account_access();

create function public.bird_account_access(op text, p jsonb) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare
  invalid constant jsonb := '{"ok":false,"code":"invalid"}';
  ident uuid;
  sub bird.subscription_plans;
  rev integer := 0;
  x jsonb := '{}';
  base jsonb;
  receipt jsonb;
  book jsonb;
  k text;
  m integer;
  a integer;
  dm integer;
  da integer;
  today date;
  reason text;
begin
  if op is null or op not in ('read','save','usage','history','offer')
     or jsonb_typeof(p) is distinct from 'object' or p->>'uid' is null then return invalid; end if;
  ident := (p->>'uid')::uuid;
  perform pg_advisory_xact_lock(hashtextextended('bird_subscription:' || ident::text,0));
  select s.* into sub from bird.member_plan_ids r join bird.subscription_plans s on s.id=r.plan_id
    where r.user_id=ident and s.tier in ('free','pro') for share of s;
  if not found then return '{"ok":false,"code":"not_found"}'; end if;
  select version,case when plan_id=sub.id then rights else '{}'::jsonb end into rev,x
    from bird.account_access where user_id=ident;
  if not found then rev:=0; x:='{}'; end if;
  if op='offer' then
    receipt:=public.bird_cloud_usage('offer',p);
    if x ? 'models' and receipt->'offer'->>'plan_id'=sub.id then
      receipt:=jsonb_set(receipt,'{offer,allowed_models}',x->'models');
    end if;
    return receipt;
  end if;
  if op in ('read','save') then
    select case when published then models else '[]'::jsonb end into book
      from bird.cloud_prices order by version desc limit 1 for share;
    book:=coalesce(book,'[]');
    sub.messages:=coalesce(sub.messages,(p->'defaults'->sub.tier->>'messages')::integer);
    sub.agent:=coalesce(sub.agent,(p->'defaults'->sub.tier->>'agent')::integer);
    if sub.messages is null or sub.agent is null then return invalid; end if;
    if op='save' then
      if p - array['uid','version','plan_id','overrides','defaults'] <> '{}'
        or jsonb_typeof(p->'version') is distinct from 'number'
        or jsonb_typeof(p->'overrides') is distinct from 'object' then return invalid; end if;
      if p->>'plan_id' is distinct from sub.id or p->'version' is distinct from to_jsonb(rev)
        then return '{"ok":false,"code":"conflict"}'; end if;
      x:=p->'overrides';
      if x-array['chat','agent','files','studio','office','connectors','sandbox','sandbox_limit',
                 'images','max_reflexion','models','daily_messages','daily_agent'] <> '{}'
        or jsonb_path_exists(x-array['sandbox_limit','images','max_reflexion','models','daily_messages','daily_agent'],
                             'strict $.* ? (@.type() != "boolean")')
        or (x ? 'max_reflexion' and coalesce(x->>'max_reflexion','') not in
            ('colibri','hirondelle','faucon','chouette','albatros'))
        then return invalid; end if;
      foreach k in array array['sandbox_limit','images','daily_messages','daily_agent'] loop
        if x ? k and (jsonb_typeof(x->k)<>'number' or (x->>k) !~ '^[0-9]{1,7}$') then return invalid; end if;
      end loop;
      m:=coalesce((x->>'daily_messages')::integer,sub.messages);
      a:=coalesce((x->>'daily_agent')::integer,sub.agent);
      if m>1000000 or a>1000000 or (m>0 and a>m)
        or (x->>'images')::integer>1000 or (x->>'sandbox_limit')::integer not between 1 and 10
        or (x ? 'sandbox_limit' and (sub.access||x)->'sandbox'='false')
        or ((sub.id='free' or coalesce(sub.price_cents,0)<=0)
           and (x ? 'sandbox_limit' or x->'sandbox'='true' or (x->>'images')::integer>0))
        then return invalid; end if;
      if x ? 'models' then
        if jsonb_typeof(x->'models')<>'array' then return invalid; end if;
        if jsonb_array_length(x->'models')>31 or jsonb_array_length(x->'models')<>(
          select count(distinct item->>'id') from jsonb_array_elements(book) item
            where item->'enabled'='true' and item->>'id' not in ('bird35','bird-factory')
              and x->'models' ? (item->>'id')) then return invalid; end if;
      end if;
      rev:=rev+1;
      insert into bird.account_access(user_id,plan_id,version,rights) values(ident,sub.id,rev,x)
        on conflict(user_id) do update set plan_id=excluded.plan_id,version=excluded.version,rights=excluded.rights;
    end if;
    return jsonb_build_object('ok',true,'version',rev,'plan',to_jsonb(sub),'overrides',x,
      'models',(select coalesce(jsonb_agg(item-array['provider','remote_model','context','vision','input_micros',
         'output_micros','cost_input_micros','cost_output_micros','cost_cached_input_micros','cached_input_micros']),'[]')
        from jsonb_array_elements(book) item where item->'enabled'='true' and item->>'id' not in ('bird35','bird-factory')));
  end if;
  if op='history' then
    receipt:=public.bird_subscriptions('history',p);
  else
    dm:=(p->>'dm')::integer; da:=(p->>'da')::integer; today:=(p->>'d')::date;
    if dm is null or da is null or dm not between -5 and 5 or da not between -5 and 5 then return invalid; end if;
    if not (x ?| array['daily_messages','daily_agent']) then
      receipt:=public.bird_plan_usage(ident,today,dm,da,p->'defaults');
    else
      -- This call takes the normal daily row lock, prunes expired rows and validates the deployment defaults.
      receipt:=public.bird_plan_usage(ident,today,0,0,p->'defaults');
      m:=coalesce((x->>'daily_messages')::integer,(receipt->'plan'->>'messages')::integer);
      a:=coalesce((x->>'daily_agent')::integer,(receipt->'plan'->>'agent')::integer);
      if dm>0 and m>0 and (receipt->>'m')::bigint+dm>m then reason:='messages';
      elsif da>0 and a>0 and (receipt->>'a')::bigint+da>a then reason:='agent';
      elsif dm<>0 or da<>0 then
        update bird.usage_daily set messages=greatest(0,messages+dm),agent=greatest(0,agent+da)
          where user_id=ident and day=today returning messages,agent into strict m,a;
        receipt:=receipt||jsonb_build_object('m',m,'a',a);
      end if;
      receipt:=receipt||jsonb_build_object('ok',reason is null,'scope',reason);
    end if;
  end if;
  if x='{}' or receipt->'plan'->>'id' is distinct from sub.id then return receipt; end if;
  base:=(receipt->'plan'->'access')||(x-array['models','daily_messages','daily_agent']);
  if base->'sandbox'='false' then base:=base-'sandbox_limit'; end if;
  receipt:=jsonb_set(receipt,'{plan,access}',base);
  if x ? 'daily_messages' then receipt:=jsonb_set(receipt,'{plan,messages}',x->'daily_messages'); end if;
  if x ? 'daily_agent' then receipt:=jsonb_set(receipt,'{plan,agent}',x->'daily_agent'); end if;
  return receipt;
end;
$$;
revoke all on function public.bird_account_access(text,jsonb) from public, anon, authenticated;
grant execute on function public.bird_account_access(text,jsonb) to service_role;
