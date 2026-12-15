-- Server-only inference estimates. Updating these never changes a plan, a price or a balance.
create table bird.model_energy (
  model_id text primary key check (model_id ~ '^[a-z][a-z0-9-]{0,47}$'),
  revision integer not null check (revision > 0),
  wh_per_1k_in numeric,
  wh_per_1k_out numeric,
  constraint valid_pair check (
    (wh_per_1k_in is null and wh_per_1k_out is null) or
    (wh_per_1k_in is not null and wh_per_1k_out is not null and
     wh_per_1k_in between 0.000001 and 10000 and wh_per_1k_out between 0.000001 and 10000)
  )
);
alter table bird.model_energy enable row level security;
revoke all on bird.model_energy from public, anon, authenticated;

create function public.bird_model_energy(op text, p jsonb)
returns jsonb language plpgsql security definer set search_path = '' as $$
declare item bird.model_energy;
begin
  if op = 'read' then
    return jsonb_build_object('ok', true, 'profiles',
        coalesce((select jsonb_agg(to_jsonb(e)) from bird.model_energy e), '[]'::jsonb));
  elsif op = 'save' and (p->>'revision')::integer >= 0 then
    if (p->>'revision')::integer = 0 then
      insert into bird.model_energy(model_id, revision, wh_per_1k_in, wh_per_1k_out)
      values (p->>'model_id', 1, (p->>'wh_per_1k_in')::numeric, (p->>'wh_per_1k_out')::numeric)
      on conflict do nothing returning * into item;
    else
      update bird.model_energy set revision = revision+1,
        wh_per_1k_in = (p->>'wh_per_1k_in')::numeric, wh_per_1k_out = (p->>'wh_per_1k_out')::numeric
        where model_id = p->>'model_id' and revision = (p->>'revision')::integer returning * into item;
    end if;
    if found then
      return jsonb_build_object('ok',true,'profile',to_jsonb(item));
    end if;
    return jsonb_build_object('ok',false,'code','conflict');
  end if;
  return jsonb_build_object('ok',false,'code','invalid');
end;
$$;
revoke all on function public.bird_model_energy(text,jsonb) from public, anon, authenticated;
grant execute on function public.bird_model_energy(text,jsonb) to service_role;
