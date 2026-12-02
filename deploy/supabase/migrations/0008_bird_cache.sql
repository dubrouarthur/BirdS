-- Bird: the shared cache of repeated questions (docs/CACHES.md), used only when no Upstash store is configured.
-- Keys are HMACs under the server's key (no URL, no query, no person); values are either the raw answers of fixed
-- public APIs (zlib + base64 + an HMAC of integrity, birds/harness/toolcache.py) or memos sealed with AES-GCM under
-- a key derived from the exact input (birds/harness/answer_cache.py). Every row expires (24 hours at most for the
-- memo, the source's own life for API answers) and expired rows are swept on each call.
-- Number this migration at merge time if another one took 0008.
create schema if not exists bird;

create table if not exists bird.kv_cache (
  name text primary key check (char_length(name) between 1 and 200),
  value text,
  counter bigint,
  expires_at timestamptz,
  check (value is null or octet_length(value) <= 400000)
);
create index if not exists kv_cache_expires_at on bird.kv_cache (expires_at);

alter table bird.kv_cache enable row level security;  -- no policy: never readable with a publishable key
revoke all on schema bird from public, anon, authenticated;
revoke all on all tables in schema bird from public, anon, authenticated;

-- One call = a list of Redis-like commands (32 at most), applied in order, results in order:
--   ["GET", name]                    ->  the value (text) or the counter (as text), or null
--   ["SET", name, value, "EX", secs] ->  "OK"
--   ["DEL", name]                    ->  1 if it existed, else 0
--   ["INCRBY", name, by]             ->  the new counter (an expired one restarts from zero)
--   ["EXPIREAT", name, unix_seconds] ->  1 if the row exists, else 0
create or replace function public.bird_cache(cmds jsonb)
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
  t text;
  out_rows jsonb := '[]'::jsonb;
begin
  if cmds is null or jsonb_typeof(cmds) <> 'array' or jsonb_array_length(cmds) > 32 then
    raise exception 'bad commands';
  end if;
  delete from bird.kv_cache
   where name in (select name from bird.kv_cache where expires_at is not null and expires_at <= now() limit 200);
  for cmd in select * from jsonb_array_elements(cmds) loop
    op := cmd->>0;
    k := cmd->>1;
    if k is null or char_length(k) < 1 or char_length(k) > 200 then
      raise exception 'bad key';
    end if;
    if op = 'GET' then
      select coalesce(c.value, c.counter::text) into t from bird.kv_cache c
       where c.name = k and (c.expires_at is null or c.expires_at > now());
      out_rows := out_rows || case when found then to_jsonb(t) else 'null'::jsonb end;
    elsif op = 'SET' then
      if upper(coalesce(cmd->>3, '')) <> 'EX' or (cmd->>4)::double precision <= 0 then
        raise exception 'SET needs EX seconds';
      end if;
      insert into bird.kv_cache as c (name, value, counter, expires_at)
      values (k, cmd->>2, null, now() + make_interval(secs => least((cmd->>4)::double precision, 2592000)))
      on conflict (name) do update set value = excluded.value, counter = null, expires_at = excluded.expires_at;
      out_rows := out_rows || to_jsonb('OK'::text);
    elsif op = 'DEL' then
      delete from bird.kv_cache where name = k;
      out_rows := out_rows || to_jsonb(case when found then 1 else 0 end);
    elsif op = 'INCRBY' then
      insert into bird.kv_cache as c (name, counter) values (k, (cmd->>2)::bigint)
      on conflict (name) do update
        set counter = case when c.expires_at is not null and c.expires_at <= now() then excluded.counter
                           else coalesce(c.counter, 0) + excluded.counter end,
            value = null,
            expires_at = case when c.expires_at is not null and c.expires_at <= now() then null else c.expires_at end
      returning counter into v;
      out_rows := out_rows || to_jsonb(v);
    elsif op = 'EXPIREAT' then
      update bird.kv_cache set expires_at = to_timestamp((cmd->>2)::double precision) where name = k;
      out_rows := out_rows || to_jsonb(case when found then 1 else 0 end);
    else
      raise exception 'unsupported command';
    end if;
  end loop;
  return out_rows;
end;
$$;

revoke all on function public.bird_cache(jsonb) from public, anon, authenticated;
grant execute on function public.bird_cache(jsonb) to service_role;
