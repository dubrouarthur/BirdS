-- Bird: shared daily quota counters (anonymous). Keys are HMAC fingerprints that change every day; no IP address,
-- no account, no message content is ever stored. Rows expire (two days at most) and are swept on each call.
create schema if not exists bird;

create table if not exists bird.quota_counters (
  name text primary key check (char_length(name) between 1 and 200),
  value bigint not null default 0,
  expires_at timestamptz
);
create index if not exists quota_counters_expires_at on bird.quota_counters (expires_at);

alter table bird.quota_counters enable row level security;
revoke all on schema bird from public, anon, authenticated;
revoke all on all tables in schema bird from public, anon, authenticated;

-- One call = a list of Redis-like commands, applied in order, results in order:
--   ["INCRBY", name, by]  ->  new value (an expired counter restarts from zero)
--   ["EXPIREAT", name, unix_seconds]  ->  1 if the counter exists, else 0
--   ["GET", name]  ->  the value as text, or null
create or replace function public.bird_quota(cmds jsonb)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  cmd jsonb;
  op text;
  k text;
  v bigint;
  out_rows jsonb := '[]'::jsonb;
begin
  if cmds is null or jsonb_typeof(cmds) <> 'array' or jsonb_array_length(cmds) > 32 then
    raise exception 'bad commands';
  end if;
  delete from bird.quota_counters
   where name in (select name from bird.quota_counters where expires_at is not null and expires_at <= now() limit 200);
  for cmd in select * from jsonb_array_elements(cmds) loop
    op := cmd->>0;
    k := cmd->>1;
    if k is null or char_length(k) < 1 or char_length(k) > 200 then
      raise exception 'bad key';
    end if;
    if op = 'INCRBY' then
      insert into bird.quota_counters as c (name, value) values (k, (cmd->>2)::bigint)
      on conflict (name) do update
        set value = case when c.expires_at is not null and c.expires_at <= now() then excluded.value
                         else c.value + excluded.value end,
            expires_at = case when c.expires_at is not null and c.expires_at <= now() then null else c.expires_at end
      returning value into v;
      out_rows := out_rows || to_jsonb(v);
    elsif op = 'EXPIREAT' then
      update bird.quota_counters set expires_at = to_timestamp((cmd->>2)::double precision) where name = k;
      out_rows := out_rows || to_jsonb(case when found then 1 else 0 end);
    elsif op = 'GET' then
      select value into v from bird.quota_counters
       where name = k and (expires_at is null or expires_at > now());
      out_rows := out_rows || case when found then to_jsonb(v::text) else 'null'::jsonb end;
    else
      raise exception 'unsupported command';
    end if;
  end loop;
  return out_rows;
end;
$$;

revoke all on function public.bird_quota(jsonb) from public, anon, authenticated;
grant execute on function public.bird_quota(jsonb) to service_role;
