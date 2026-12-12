-- A program is an immutable description of a partner track. Only its invitation
-- digest and availability can change, so previous attestations remain verifiable.
create schema if not exists bird;
create table if not exists bird.academy_programs (
  id uuid primary key default gen_random_uuid(),
  partner text not null check (char_length(partner) between 2 and 80),
  title text not null check (char_length(title) between 2 and 120),
  logo text not null check (logo like 'data:image/png;base64,iVBORw0KGgo%' and octet_length(logo) <= 87406),
  courses text[] not null check (
    cardinality(courses) between 1 and 8 and array_position(courses, null) is null
    and array_to_string(courses, ',') ~ '^[a-z0-9-]{2,24}(,[a-z0-9-]{2,24}){0,7}$'
  ),
  code_hash text unique check (code_hash ~ '^[0-9a-f]{64}$'),
  active boolean not null default true,
  created_at timestamptz not null default now()
);

-- One current enrollment per account. No names, addresses, answers, scores or certificate history.
create table if not exists bird.academy_enrollments (
  user_id uuid primary key references auth.users (id) on delete cascade,
  program_id uuid not null references bird.academy_programs (id)
);
create index if not exists academy_enrollments_by_program on bird.academy_enrollments (program_id);

alter table bird.academy_programs enable row level security;
alter table bird.academy_enrollments enable row level security;
revoke all on bird.academy_programs, bird.academy_enrollments from public, anon, authenticated, service_role;
grant usage on schema bird to service_role;
grant select, insert, update (code_hash, active) on bird.academy_programs to service_role;
grant select, insert, delete on bird.academy_enrollments to service_role;
drop policy if exists programs_server on bird.academy_programs;
create policy programs_server on bird.academy_programs to service_role using (true) with check (true);
drop policy if exists enrollments_server on bird.academy_enrollments;
create policy enrollments_server on bird.academy_enrollments to service_role using (true) with check (true);

-- p_uid comes from Bird's authenticated chat session, never from the browser.
-- Admin operations are gated by the existing console. The public verification
-- lookup is only requested after Bird has checked the attestation signature.
create or replace function public.bird_academy_programs(p_op text, p_uid uuid, p_args jsonb)
returns jsonb language plpgsql security invoker set search_path = ''
as $$
declare
  item bird.academy_programs%rowtype;
  pid uuid := (p_args->>'id')::uuid;
  owner_view boolean := p_op in ('mine','join','leave','issue');
  result jsonb;
  rows_json jsonb;
begin
  if p_op is null or p_args is null or jsonb_typeof(p_args) <> 'object' or owner_view <> (p_uid is not null) then
    raise exception 'invalid academy program request';
  end if;
  if p_op = 'list' then
    select coalesce(jsonb_agg(jsonb_build_object(
        'id', p.id, 'partner', p.partner, 'title', p.title, 'logo', p.logo, 'courses', p.courses,
        'active', p.active, 'has_code', p.code_hash is not null, 'created_at', p.created_at,
        'enrolled', (select count(*) from bird.academy_enrollments where program_id = p.id)
      ) order by p.created_at desc, p.id), '[]'::jsonb) into rows_json
      from (select * from bird.academy_programs order by created_at desc, id
            limit 20 offset greatest(0, least(399980, coalesce((p_args->>'offset')::integer, 0)))) p;
    return jsonb_build_object('programs', rows_json, 'total', (select count(*) from bird.academy_programs));
  elsif p_op = 'create' then
    if p_args->>'hash' is null then raise exception 'missing code digest'; end if;
    insert into bird.academy_programs (partner, title, logo, courses, code_hash)
      values (p_args->>'partner', p_args->>'title', p_args->>'logo',
              array(select jsonb_array_elements_text(p_args->'courses')), p_args->>'hash')
      returning * into item;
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
                              'logo', item.logo, 'courses', item.courses, 'active', item.active);
  if not owner_view and p_op <> 'verify' then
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
