-- 0028 remains the source of truth for program IDs, course order, account
-- enrollments and invitation digests. Existing programs are never shareable
-- anonymously. Only service-role calls from Bird's server can use this RPC.
alter table bird.academy_programs add column if not exists self_service boolean not null default false;
alter table bird.academy_programs drop constraint if exists academy_programs_logo_check;
alter table bird.academy_programs add constraint academy_programs_logo_check check (
  (self_service and logo = '') or
  (logo like 'data:image/png;base64,iVBORw0KGgo%' and octet_length(logo) <= 87406)
);
revoke update (self_service) on bird.academy_programs from public, anon, authenticated, service_role;

-- Removable independently of the signed program, never joined to public queries.
-- No IP address, learner identity, answer, score or raw invitation is collected here.
create table if not exists bird.academy_program_contacts (
  program_id uuid primary key references bird.academy_programs (id) on delete cascade,
  contact_first text not null check (char_length(btrim(contact_first)) between 1 and 80),
  contact_last text not null check (char_length(btrim(contact_last)) between 1 and 80),
  contact_email text not null check (
    char_length(contact_email) <= 254 and contact_email = lower(contact_email)
    and contact_email ~ '^[^@[:space:]]+@[^@[:space:]]+[.][^@[:space:]]+$'
  ),
  created_at timestamptz not null default now()
);
create index if not exists academy_program_contacts_recent on bird.academy_program_contacts (contact_email, created_at);
alter table bird.academy_program_contacts enable row level security;
revoke all on bird.academy_program_contacts from public, anon, authenticated, service_role;
grant select, insert on bird.academy_program_contacts to service_role;
drop policy if exists program_contacts_server on bird.academy_program_contacts;
create policy program_contacts_server on bird.academy_program_contacts to service_role using (true) with check (true);

create or replace function public.bird_academy_programs(p_op text, p_uid uuid, p_args jsonb)
returns jsonb language plpgsql security invoker set search_path = ''
as $$
declare
  item bird.academy_programs%rowtype;
  pid uuid := (p_args->>'id')::uuid;
  owner_view boolean := p_op in ('mine','join','leave','issue');
  email text := lower(btrim(p_args->>'contact_email'));
  result jsonb;
  rows_json jsonb;
begin
  if p_op is null or p_args is null or jsonb_typeof(p_args) <> 'object' or owner_view <> (p_uid is not null) then
    raise exception 'invalid academy program request';
  end if;
  if p_op = 'list' then
    select coalesce(jsonb_agg(jsonb_build_object(
        'id', p.id, 'partner', p.partner, 'title', p.title, 'logo', p.logo, 'courses', p.courses,
        'self_service', p.self_service, 'contact_first', c.contact_first, 'contact_last', c.contact_last,
        'contact_email', c.contact_email, 'active', p.active, 'has_code', p.code_hash is not null, 'created_at', p.created_at,
        'enrolled', (select count(*) from bird.academy_enrollments where program_id = p.id)
      ) order by p.created_at desc, p.id), '[]'::jsonb) into rows_json
      from (select * from bird.academy_programs order by created_at desc, id
            limit 20 offset greatest(0, least(399980, coalesce((p_args->>'offset')::integer, 0)))) p
      left join bird.academy_program_contacts c on c.program_id = p.id;
    return jsonb_build_object('programs', rows_json, 'total', (select count(*) from bird.academy_programs));
  elsif p_op in ('create', 'publish') then
    if p_args->>'hash' is null then raise exception 'missing code digest'; end if;
    if p_op = 'publish' then
      -- A shared limit even with concurrent requests to different API workers.
      -- The transaction lock is scoped to the normalized address, never to the table.
      perform pg_advisory_xact_lock(hashtextextended('bird:academy:publish:' || email, 0));
      if (select count(*) from bird.academy_program_contacts
          where contact_email = email and created_at > now() - interval '1 hour') >= 3 then
        return '{"error":"rate_limited"}';
      end if;
    end if;
    insert into bird.academy_programs (partner, title, logo, courses, code_hash, self_service)
      values (p_args->>'partner', p_args->>'title', p_args->>'logo',
              array(select jsonb_array_elements_text(p_args->'courses')), p_args->>'hash', p_op = 'publish')
      returning * into item;
    if p_op = 'publish' then
      insert into bird.academy_program_contacts (program_id, contact_first, contact_last, contact_email)
      values (item.id, p_args->>'contact_first', p_args->>'contact_last', email);
    end if;
  elsif p_op in ('preview', 'public_issue') then
    -- Anonymous links are read-only. Check the current invitation and the
    -- requested certificate ID together. Historical partnerships are excluded.
    select * into item from bird.academy_programs
      where self_service and active and code_hash = p_args->>'hash'
        and (p_op = 'preview' or id = pid) for share;
    if not found then return '{"error":"invalid_code"}'; end if;
  elsif p_op in ('pause', 'resume', 'rotate', 'revoke') then
    if p_op = 'rotate' and p_args->>'hash' is null then raise exception 'missing code digest'; end if;
    update bird.academy_programs
       set active = case when p_op = 'pause' then false when p_op = 'resume' then true else active end,
           code_hash = case when p_op = 'rotate' then p_args->>'hash' when p_op = 'revoke' then null else code_hash end
     where id = pid returning * into item;
  elsif p_op = 'join' then
    -- Lock the matching invitation against rotation, suspension and revocation.
    select * into item from bird.academy_programs where active and code_hash = p_args->>'hash' for share;
    if not found then return '{"error":"invalid_code"}'; end if;
    insert into bird.academy_enrollments (user_id, program_id) values (p_uid, item.id)
      on conflict (user_id) do nothing;
    if not found and not exists (
      select 1 from bird.academy_enrollments where user_id = p_uid and program_id = item.id
    ) then return '{"error":"already_enrolled"}'; end if;
  elsif p_op = 'leave' then
    delete from bird.academy_enrollments where user_id = p_uid and program_id = pid;
    if not found then return '{"error":"not_enrolled"}'; end if;
    return '{"program":null}';
  elsif p_op = 'mine' then
    select p.* into item from bird.academy_programs p
      join bird.academy_enrollments e on e.program_id = p.id where e.user_id = p_uid;
    if not found then return '{"program":null}'; end if;
  elsif p_op = 'issue' then
    -- Check enrollment and availability in a single snapshot. Hold the program against pause.
    select p.* into item from bird.academy_programs p
      join bird.academy_enrollments e on e.program_id = p.id
      where p.id = pid and e.user_id = p_uid for share of p;
    if not found then return '{"error":"not_enrolled"}'; end if;
    if not item.active then return '{"error":"program_inactive"}'; end if;
  elsif p_op = 'verify' then
    select * into item from bird.academy_programs where id = pid;
  else
    raise exception 'invalid academy program operation';
  end if;
  if item.id is null then return '{"error":"program_not_found"}'; end if;
  result := jsonb_build_object('id', item.id, 'partner', item.partner, 'title', item.title,
                              'logo', item.logo, 'courses', item.courses, 'active', item.active,
                              'self_service', item.self_service);
  if p_op in ('create', 'pause', 'resume', 'rotate', 'revoke') then
    result := result || jsonb_build_object(
      'has_code', item.code_hash is not null, 'created_at', item.created_at,
      'enrolled', (select count(*) from bird.academy_enrollments where program_id = item.id)
    );
  end if;
  return jsonb_build_object('program', result);
end;
$$;
revoke all on function public.bird_academy_programs(text,uuid,jsonb) from public, anon, authenticated;
grant execute on function public.bird_academy_programs(text,uuid,jsonb) to service_role;
notify pgrst, 'reload schema';
