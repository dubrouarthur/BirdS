-- Bird: the messages of « Nous écrire » (birds/web/contact.py, the « Bird est en bêta » dialog), read by the owner in
-- the console (/admin, « Demandes » → « Messages », docs/ADMIN.md).
--
-- What is stored: the message (plain text, 10 to 4,000 characters), the reply address and the name when the person
-- gave them, the language, when it came, when the owner read it and whether it was also e-mailed to him. No IP
-- address, no conversation, no account. Kept one year: every new message purges the older ones (op 'purge' too).
--
-- Same conventions as 0003/0004/0006/0007/0008/0012/0013/0014/0016: private schema `bird`, row level security ON and
-- no policy for anon or authenticated (no browser ever reads this table: the page goes through Bird's server), one
-- security-definer entry point with an empty search_path, executable by service_role only.
create schema if not exists bird;

create table if not exists bird.contact_messages (
  id uuid primary key default gen_random_uuid(),
  created_at timestamptz not null default now(),
  lang text not null default 'fr' check (lang in ('fr', 'en')),
  name text check (name is null or char_length(name) between 1 and 120),
  email text check (email is null or (char_length(email) between 3 and 254 and email = lower(email))),
  message text not null check (char_length(message) between 10 and 4000),
  read_at timestamptz,
  mailed_at timestamptz
);

create index if not exists contact_messages_created on bird.contact_messages (created_at desc);

alter table bird.contact_messages enable row level security;
revoke all on bird.contact_messages from public, anon, authenticated;

-- op 'add'    args {message, email, name, lang}  -> {"ok": true, "id"}       (purges the messages older than a year)
-- op 'mailed' args {id}                          -> {"ok": bool}              (also e-mailed to the owner)
-- op 'list'   args {lim, off, unread}            -> {"total", "unread", "rows": [...]}, newest first
-- op 'read'   args {id, read}                    -> {"ok": bool}              (read: true marks read, false unread)
-- op 'count'  args {}                            -> {"unread"}
-- op 'purge'  args {}                            -> {"deleted"}
create or replace function public.bird_contact(op text, args jsonb)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_message text;
  v_email text;
  v_name text;
  v_lang text;
  v_id uuid;
  v_lim int;
  v_off int;
  v_unread boolean;
  n int;
begin
  args := coalesce(args, '{}'::jsonb);
  if op = 'add' then
    v_message := btrim(coalesce(args->>'message', ''));
    v_email := nullif(lower(btrim(coalesce(args->>'email', ''))), '');
    v_name := nullif(btrim(coalesce(args->>'name', '')), '');
    v_lang := case when args->>'lang' = 'en' then 'en' else 'fr' end;
    if char_length(v_message) not between 10 and 4000 then
      raise exception 'bad message';
    end if;
    if v_email is not null and (v_email !~ '^[^@\s]+@[^@\s]+\.[^@\s]+$' or char_length(v_email) > 254) then
      raise exception 'bad email';
    end if;
    delete from bird.contact_messages where created_at < now() - interval '1 year';
    insert into bird.contact_messages (lang, name, email, message)
    values (v_lang, left(v_name, 120), v_email, v_message)
    returning id into v_id;
    return jsonb_build_object('ok', true, 'id', v_id);
  elsif op = 'mailed' then
    update bird.contact_messages set mailed_at = coalesce(mailed_at, now()) where id = (args->>'id')::uuid;
    get diagnostics n = row_count;
    return jsonb_build_object('ok', n = 1);
  elsif op = 'list' then
    v_lim := least(greatest(coalesce((args->>'lim')::int, 50), 1), 200);
    v_off := greatest(coalesce((args->>'off')::int, 0), 0);
    v_unread := coalesce((args->>'unread')::boolean, false);
    return jsonb_build_object(
      'total', (select count(*) from bird.contact_messages m where not v_unread or m.read_at is null),
      'unread', (select count(*) from bird.contact_messages m where m.read_at is null),
      'rows', coalesce((
        select jsonb_agg(to_jsonb(r) order by r.created_at desc)
          from (select m.id, m.created_at, m.lang, m.name, m.email, m.message, m.read_at, m.mailed_at
                  from bird.contact_messages m
                 where not v_unread or m.read_at is null
                 order by m.created_at desc
                 limit v_lim offset v_off) r
      ), '[]'::jsonb));
  elsif op = 'read' then
    update bird.contact_messages
       set read_at = case when coalesce((args->>'read')::boolean, true) then coalesce(read_at, now()) else null end
     where id = (args->>'id')::uuid;
    get diagnostics n = row_count;
    return jsonb_build_object('ok', n = 1);
  elsif op = 'count' then
    return jsonb_build_object('unread', (select count(*) from bird.contact_messages where read_at is null));
  elsif op = 'purge' then
    delete from bird.contact_messages where created_at < now() - interval '1 year';
    get diagnostics n = row_count;
    return jsonb_build_object('deleted', n);
  end if;
  raise exception 'bad op';
end;
$$;

revoke all on function public.bird_contact(text, jsonb) from public, anon, authenticated;
grant execute on function public.bird_contact(text, jsonb) to service_role;
