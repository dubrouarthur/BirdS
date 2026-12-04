-- Bird: « Lien de partage » (birds/web/share.py, docs/SHARE.md). A signed-in person shares a conversation as a
-- read-only SNAPSHOT, taken when the link is made: the messages written afterwards are never in it.
--
-- What is stored, per link:
--   - its id (22 characters of a 128-bit random value: a link cannot be guessed), its owner, the conversation it was
--     taken from (the owner's own id, to say « déjà partagée » in the menu), dates (made, expires, last seen), a view
--     counter and the number of messages, in clear;
--   - the title and the snapshot SEALED by Bird's server (AES-256-GCM, BIRD_DATA_KEY, kept out of this database, like
--     the synced workspace of 0008): the database alone reveals no title and no message.
-- Revoking deletes the row at once (nothing kept « just in case »); an expired link is deleted the first time it is
-- asked for, and every expired row of a person goes when that person lists or makes links. Deleting the account
-- cascades (auth.users).
--
-- Same conventions as 0003/0004/0006/0007/0008: private schema `bird`, row level security ON and no policy for anon or
-- authenticated (no browser ever reads this table: the page goes through Bird's server), one security-definer entry
-- point with an empty search_path, executable by service_role only. bytea crosses JSON as base64.
create schema if not exists bird;

create table if not exists bird.share_links (
  id text primary key check (id ~ '^[A-Za-z0-9_-]{22}$'),
  user_id uuid not null references auth.users (id) on delete cascade,
  conv_id text not null check (conv_id ~ '^[A-Za-z0-9_-]{1,80}$'),
  created timestamptz not null default now(),
  expires timestamptz,  -- null: until the owner revokes it
  n integer not null check (n between 1 and 2000),
  views integer not null default 0,
  last_view timestamptz,
  key_id text not null check (key_id ~ '^[a-z0-9]{1,8}$'),
  meta bytea not null check (octet_length(meta) < 4096),
  body bytea not null check (octet_length(body) < 2500000),
  bytes integer not null default 0
);
create index if not exists share_links_user on bird.share_links (user_id, created desc);
create index if not exists share_links_expires on bird.share_links (expires) where expires is not null;

-- links made per person and per day (the rate limit that survives a restart of the server)
create table if not exists bird.share_daily (
  user_id uuid not null references auth.users (id) on delete cascade,
  day date not null,
  made integer not null default 0,
  primary key (user_id, day)
);

alter table bird.share_links enable row level security;
alter table bird.share_daily enable row level security;
-- deny by default, explicitly: the two client roles get nothing, the server's role goes through the function below
revoke all on bird.share_links from public, anon, authenticated;
revoke all on bird.share_daily from public, anon, authenticated;

-- One entry point, one operation per call. `uid` is the account the server authenticated (ignored by `get`, which a
-- visitor without an account calls through the server with only the link's id).
-- ops: create | list | get | revoke | revoke_all | revoke_conv (a deleted conversation's links) | kill (the service's
-- owner removes a reported link: no uid, the server checks the admin account first)
create or replace function public.bird_share(op text, uid uuid, args jsonb)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  r bird.share_links;
  v_day date := (now() at time zone 'utc')::date;
  v_made integer;
  v_live integer;
  v_n integer;
begin
  args := coalesce(args, '{}'::jsonb);
  if op not in ('create', 'list', 'get', 'revoke', 'revoke_all', 'revoke_conv', 'kill') then
    raise exception 'bad_request';
  end if;

  if op = 'get' then
    select * into r from bird.share_links where id = args->>'id';
    if not found then
      return jsonb_build_object('ok', false, 'code', 'not_found');
    end if;
    if r.expires is not null and r.expires <= now() then
      delete from bird.share_links where id = r.id;
      return jsonb_build_object('ok', false, 'code', 'expired');
    end if;
    if coalesce((args->>'count')::boolean, true) then
      update bird.share_links set views = views + 1, last_view = now() where id = r.id;
    end if;
    return jsonb_build_object('ok', true, 'id', r.id, 'owner', r.user_id, 'created', r.created, 'expires', r.expires,
      'n', r.n, 'key_id', r.key_id, 'meta', encode(r.meta, 'base64'), 'body', encode(r.body, 'base64'));
  end if;

  if op = 'kill' then
    delete from bird.share_links where id = args->>'id';
    get diagnostics v_n = row_count;
    return jsonb_build_object('ok', v_n > 0, 'code', case when v_n > 0 then null else 'not_found' end);
  end if;

  if uid is null then
    raise exception 'bad_request';
  end if;
  -- every call of a person sweeps that person's expired links
  delete from bird.share_links where user_id = uid and expires is not null and expires <= now();

  if op = 'create' then
    insert into bird.share_daily (user_id, day, made) values (uid, v_day, 0) on conflict (user_id, day) do nothing;
    select made into v_made from bird.share_daily where user_id = uid and day = v_day for update;
    if v_made >= coalesce((args->>'max_day')::integer, 30) then
      return jsonb_build_object('ok', false, 'code', 'limit_day');
    end if;
    select count(*) into v_live from bird.share_links where user_id = uid;
    if v_live >= coalesce((args->>'max_live')::integer, 200) then
      return jsonb_build_object('ok', false, 'code', 'limit_live');
    end if;
    -- per hour too, here rather than in one server's memory: every instance counts the same links
    select count(*) into v_live from bird.share_links where user_id = uid and created > now() - interval '1 hour';
    if v_live >= coalesce((args->>'max_hour')::integer, 10) then
      return jsonb_build_object('ok', false, 'code', 'limit_hour');
    end if;
    insert into bird.share_links (id, user_id, conv_id, expires, n, key_id, meta, body, bytes)
    values (args->>'id', uid, args->>'conv_id', (args->>'expires')::timestamptz, (args->>'n')::integer,
            args->>'key_id', decode(args->>'meta', 'base64'), decode(args->>'body', 'base64'),
            octet_length(decode(args->>'body', 'base64')))
    returning * into r;
    update bird.share_daily set made = made + 1 where user_id = uid and day = v_day;
    delete from bird.share_daily where user_id = uid and day < v_day - 7;
    return jsonb_build_object('ok', true, 'id', r.id, 'created', r.created, 'expires', r.expires);
  end if;

  if op = 'list' then
    return jsonb_build_object('ok', true, 'items', coalesce((
      select jsonb_agg(jsonb_build_object('id', s.id, 'conv_id', s.conv_id, 'created', s.created,
               'expires', s.expires, 'n', s.n, 'views', s.views, 'last_view', s.last_view, 'key_id', s.key_id,
               'meta', encode(s.meta, 'base64')) order by s.created desc)
      from (select * from bird.share_links where user_id = uid order by created desc limit 200) s
    ), '[]'::jsonb));
  end if;

  if op = 'revoke' then
    delete from bird.share_links where user_id = uid and id = args->>'id';
    get diagnostics v_n = row_count;
    return jsonb_build_object('ok', v_n > 0, 'code', case when v_n > 0 then null else 'not_found' end);
  end if;

  if op = 'revoke_conv' then
    delete from bird.share_links where user_id = uid
      and conv_id in (select jsonb_array_elements_text(coalesce(args->'conv_ids', '[]'::jsonb)));
    get diagnostics v_n = row_count;
    return jsonb_build_object('ok', true, 'revoked', v_n);
  end if;

  -- revoke_all
  delete from bird.share_links where user_id = uid;
  get diagnostics v_n = row_count;
  return jsonb_build_object('ok', true, 'revoked', v_n);
end;
$$;
revoke all on function public.bird_share(text, uuid, jsonb) from public, anon, authenticated;
grant execute on function public.bird_share(text, uuid, jsonb) to service_role;
