-- Preserve existing messages and the service-only RPC contract of 0017.
-- One reminder per address. The optional newsletter consent is independent of follow-up.
alter table bird.contact_messages
  add column kind text not null default 'message' check (kind in ('message', 'reminder')),
  add column newsletter_at timestamptz,
  add column contacted_at timestamptz,
  add constraint contact_reminder_fields check (
    (kind = 'reminder' and email is not null) or
    (kind = 'message' and newsletter_at is null and contacted_at is null)
  );

create unique index contact_one_reminder on bird.contact_messages (email) where kind = 'reminder';

-- The service role can use this narrow entry point. It has no direct table grants.
-- Keep privileges in the private schema. Existing message writes, reads and retention are unchanged.
create function bird.contact_inbox(op text, args jsonb)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_message text;
  v_email text;
  v_lang text;
  v_id uuid;
  v_lim int;
  v_off int;
  v_unread boolean;
  v_kind text;
  v_consent timestamptz;
  v_cutoff timestamptz := now() - interval '1 year';
  n int;
begin
  args := coalesce(args, '{}'::jsonb);
  if op = 'reminder' then
    v_email := nullif(lower(btrim(coalesce(args->>'email', ''))), '');
    v_lang := case when args->>'lang' = 'en' then 'en' else 'fr' end;
    if v_email is null or (v_email !~ '^[^@\s]+@[^@\s]+\.[^@\s]+$' or char_length(v_email) > 254) then
      raise exception 'bad email';
    end if;
    if jsonb_typeof(args->'newsletter') is distinct from 'boolean' then
      raise exception 'explicit reminder preferences required';
    end if;
    v_message := case when v_lang = 'en' then 'Please contact me by email when Bird is back.'
                  else 'Je souhaite être recontacté par e-mail au retour de Bird.' end;
    if args->'newsletter' = 'true'::jsonb then v_consent := now(); end if;

    insert into bird.contact_messages as m (kind, lang, email, message, newsletter_at)
    values ('reminder', v_lang, v_email, v_message, v_consent)
    on conflict (email) where kind = 'reminder' do update
      set created_at = now(), lang = excluded.lang, message = excluded.message,
          contacted_at = null, read_at = null,
          -- An unauthenticated reminder cannot revoke or refresh an existing opt-in.
          newsletter_at = coalesce(excluded.newsletter_at,
            case when m.newsletter_at >= v_cutoff then m.newsletter_at end)
    returning id into v_id;
    return jsonb_build_object('ok', true, 'id', v_id);
  elsif op = 'list' then
    v_lim := least(greatest(coalesce((args->>'lim')::int, 50), 1), 200);
    v_off := greatest(coalesce((args->>'off')::int, 0), 0);
    v_unread := coalesce((args->>'unread')::boolean, false);
    v_kind := coalesce(args->>'kind', 'all');
    return (
      with filtered as (
        select id, created_at, lang, name, email, message, read_at, mailed_at, kind, contacted_at,
               case when newsletter_at >= v_cutoff then newsletter_at end as newsletter_at
          from bird.contact_messages
         where created_at >= v_cutoff and (not v_unread or read_at is null)
           and (v_kind = 'all' or kind = v_kind or (v_kind = 'newsletter' and newsletter_at >= v_cutoff))
      )
      select jsonb_build_object(
        'total', (select count(*) from filtered),
        'unread', (select count(*) from bird.contact_messages where read_at is null and created_at >= v_cutoff),
        'rows', coalesce((
          select jsonb_agg(to_jsonb(r) order by r.created_at desc, r.id)
            from (select * from filtered order by created_at desc, id limit v_lim offset v_off) r
        ), '[]'::jsonb))
    );
  elsif op = 'contacted' and jsonb_typeof(args->'contacted') = 'boolean' then
    update bird.contact_messages
       set contacted_at = case when (args->>'contacted')::boolean then coalesce(contacted_at, now()) end,
           read_at = case when (args->>'contacted')::boolean then coalesce(read_at, now()) else read_at end
     where id = (args->>'id')::uuid and kind = 'reminder';
  elsif op = 'unsubscribe' then
    update bird.contact_messages set newsletter_at = null
     where id = (args->>'id')::uuid and kind = 'reminder';
  elsif op = 'count' then
    return jsonb_build_object('unread', (select count(*) from bird.contact_messages where read_at is null and created_at >= v_cutoff));
  else
    raise exception 'bad op';
  end if;
  get diagnostics n = row_count;
  return jsonb_build_object('ok', n = 1);
end;
$$;

revoke all on function bird.contact_inbox(text, jsonb) from public, anon, authenticated;
grant execute on function bird.contact_inbox(text, jsonb) to service_role;

create function public.bird_contact_inbox(op text, args jsonb)
returns jsonb
language sql
security invoker
set search_path = ''
as $$
  select bird.contact_inbox(op, args);
$$;

revoke all on function public.bird_contact_inbox(text, jsonb) from public, anon, authenticated;
grant execute on function public.bird_contact_inbox(text, jsonb) to service_role;
