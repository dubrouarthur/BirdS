-- Run in a SQL console as the database owner. All writes are rolled back, no external email.
begin;
do $$
declare
  addr text := gen_random_uuid()::text || '@example.invalid';
  req jsonb := jsonb_build_object('lang','fr','email',addr,'newsletter',false);
  mid uuid;
  n bigint;
  original timestamptz;
  r jsonb;
begin
  if has_function_privilege('anon','public.bird_contact_inbox(text,jsonb)','execute')
     or has_function_privilege('authenticated','public.bird_contact_inbox(text,jsonb)','execute')
     or not has_function_privilege('service_role','public.bird_contact_inbox(text,jsonb)','execute') then
    raise exception 'unexpected grants';
  end if;
  n := (public.bird_contact_inbox('list','{"kind":"newsletter"}')->>'total')::bigint;
  mid := (public.bird_contact_inbox('reminder',req) ->> 'id')::uuid;
  if mid is null or exists (select from bird.contact_messages where id = mid and newsletter_at is not null)
    then raise exception 'a reminder must not opt in'; end if;
  r := public.bird_contact_inbox('reminder', req || jsonb_build_object('newsletter', true, 'email', upper(addr)));
  select newsletter_at into original from bird.contact_messages where id = mid;
  if (r->>'id')::uuid is distinct from mid or original is null or
     (public.bird_contact_inbox('list','{"kind":"newsletter"}')->>'total')::bigint <> n + 1
    then raise exception 'opt-in or deduplication failed'; end if;
  perform public.bird_contact_inbox('reminder', req);
  if (select newsletter_at from bird.contact_messages where id = mid) is distinct from original
    then raise exception 'contact-only request changed consent'; end if;
  if public.bird_contact_inbox('contacted',jsonb_build_object('id',mid,'contacted',true)) <> '{"ok":true}'::jsonb
    then raise exception 'could not mark contacted'; end if;
  if not exists (select from bird.contact_messages where id = mid and contacted_at is not null and read_at is not null)
    then raise exception 'contact state missing'; end if;
  if public.bird_contact_inbox('unsubscribe',jsonb_build_object('id',mid)) <> '{"ok":true}'::jsonb
    then raise exception 'could not remove consent'; end if;
  if (public.bird_contact_inbox('list','{"kind":"newsletter"}')->>'total')::bigint <> n
    then raise exception 'unsubscribe failed'; end if;
end;
$$;
select true as contact_checks_passed;
rollback;
