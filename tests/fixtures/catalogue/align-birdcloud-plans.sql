-- Historical fixture for a disposable PostgreSQL transaction only. Never run against a live catalogue.
-- One-time rollout for the 14 December offers. Only account plan definitions are
-- touched. Leave existing member assignments, receipts and inherited limits alone.
-- Replay is safe. If an operator has edited prices, stop instead of overwriting.
do $plans$
declare
  latest bird.cloud_prices;
  settings record;
  offer jsonb;
  actual bird.subscription_plans;
begin
  perform set_config('lock_timeout','1500ms',true);
  lock table bird.cloud_prices in share mode;
  select * into strict latest from bird.cloud_prices order by version desc limit 1;
  if not latest.published then raise exception 'Unpublished catalogue'; end if;
  for settings in select * from (values
      ('free', 'Free', 0, 1, null::integer, null::integer),
      ('essential', 'Essentiel', 100, 12, 150, 15),
      ('plus', 'Plus', 450, 1, 400, 40),
      ('pro', 'Premium', 1790, 1, null, null),
      ('max', 'Max', 9500, 1, 2000, 200)
    ) as defaults(id, name, cents, months, messages, missions)
  loop
    select value into strict offer from jsonb_array_elements(latest.plans) where value->>'id'=settings.id;
    if (offer->>'price_cents')::integer is distinct from settings.cents or
       (offer->>'months')::integer is distinct from settings.months then
      raise exception 'Unexpected published plan %',settings.id;
    end if;
    if settings.id in ('essential','plus','max') then
      insert into bird.subscription_plans(id,name,tier,price_cents,messages,agent,status)
      values(settings.id, settings.name, 'pro', settings.cents, settings.messages, settings.missions, 'active')
      on conflict (id) do nothing;
    elsif settings.id='pro' then
      update bird.subscription_plans set price_cents=settings.cents,version=version+1
        where id='pro' and version=1 and price_cents=1999 and name='Premium';
    end if;
    select * into strict actual from bird.subscription_plans where id=settings.id for share;
    if actual.price_cents is distinct from settings.cents or actual.status<>'active'
       or actual.tier is distinct from (case when settings.id='free' then 'free' else 'pro' end) then
      raise exception 'Account plan % changed, check its settings', settings.id;
    end if;
  end loop;
end
$plans$;
