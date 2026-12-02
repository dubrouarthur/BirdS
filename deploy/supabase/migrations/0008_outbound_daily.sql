-- Bird: which outside services and which tools the server used, per day (birds/harness/outbound.py,
-- birds/web/outbound_stats.py, the console's « Services appelés », docs/ADMIN.md). Counters only: a service class
-- (« model », « supabase », « searxng », « wikipedia », « openverse », « pages »…) or a tool name, never a URL, a host,
-- a query or a person. The same conventions as 0003/0004/0007: private schema, row level security on and no policy,
-- functions security definer with an empty search_path, executable by service_role only.
create schema if not exists bird;

create table if not exists bird.outbound_daily (
  day date not null,
  kind text not null check (kind in ('service', 'tool')),
  name text not null check (name ~ '^[a-z][a-z0-9_]{0,39}$'),
  calls bigint not null default 0 check (calls >= 0),
  errors bigint not null default 0 check (errors >= 0),
  -- latency histogram (ms): < 100, < 250, < 500, < 1000, < 2500, < 5000, < 10000, >= 10000 (tools: zeros)
  ms bigint[] not null default '{0,0,0,0,0,0,0,0}' check (cardinality(ms) = 8),
  primary key (day, kind, name)
);

alter table bird.outbound_daily enable row level security;
revoke all on table bird.outbound_daily from public, anon, authenticated;

-- add one instance's counts since its last flush: rows = [{"kind", "name", "calls", "errors", "ms": [8 ints]}]
create or replace function public.bird_outbound_add(d date, rows jsonb)
returns integer
language plpgsql
security definer
set search_path = ''
as $$
declare
  r jsonb;
  n integer := 0;
  h bigint[];
begin
  if d is null or jsonb_typeof(rows) is distinct from 'array' or jsonb_array_length(rows) > 200 then
    raise exception 'bad_request';
  end if;
  for r in select value from jsonb_array_elements(rows) loop
    if r->>'kind' not in ('service', 'tool') or coalesce(r->>'name', '') !~ '^[a-z][a-z0-9_]{0,39}$' then
      continue;
    end if;
    h := array(
      select greatest(0, coalesce((r->'ms'->>i)::bigint, 0)) from generate_series(0, 7) as i order by i
    );
    insert into bird.outbound_daily as o (day, kind, name, calls, errors, ms)
    values (d, r->>'kind', r->>'name', greatest(0, coalesce((r->>'calls')::bigint, 0)),
            greatest(0, coalesce((r->>'errors')::bigint, 0)), h)
    on conflict (day, kind, name) do update
      set calls = o.calls + excluded.calls,
          errors = o.errors + excluded.errors,
          ms = array(select o.ms[i] + excluded.ms[i] from generate_series(1, 8) as i order by i);
    n := n + 1;
  end loop;
  delete from bird.outbound_daily where day < d - 60;  -- two months at most
  return n;
end;
$$;

-- the console: totals per service and per tool over the last `days` days (7 or 30), and the calls per day
create or replace function public.bird_admin_outbound(today date, days integer)
returns jsonb
language sql
stable
security definer
set search_path = ''
as $$
  with span as (
    select coalesce(today, current_date) as d, least(greatest(coalesce(days, 7), 1), 60) as n
  ),
  rows_in as (
    select o.* from bird.outbound_daily o, span where o.day > span.d - span.n and o.day <= span.d
  ),
  agg as (
    select kind, name, sum(calls)::bigint as calls, sum(errors)::bigint as errors,
           array[sum(ms[1]), sum(ms[2]), sum(ms[3]), sum(ms[4]), sum(ms[5]), sum(ms[6]), sum(ms[7]), sum(ms[8])]::bigint[] as ms
    from rows_in group by kind, name
  )
  select jsonb_build_object(
    'available', true,
    'rows', coalesce((select jsonb_agg(jsonb_build_object('kind', kind, 'name', name, 'calls', calls, 'errors', errors,
                                                          'ms', to_jsonb(ms)) order by calls desc) from agg), '[]'::jsonb),
    'daily', coalesce((select jsonb_agg(jsonb_build_object('day', day, 'calls', c) order by day)
                       from (select day, sum(calls)::bigint as c from rows_in where kind = 'service' group by day) z),
                      '[]'::jsonb)
  );
$$;

revoke all on function public.bird_outbound_add(date, jsonb) from public, anon, authenticated;
revoke all on function public.bird_admin_outbound(date, integer) from public, anon, authenticated;
grant execute on function public.bird_outbound_add(date, jsonb) to service_role;
grant execute on function public.bird_admin_outbound(date, integer) to service_role;
