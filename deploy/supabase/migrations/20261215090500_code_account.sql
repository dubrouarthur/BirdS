-- Private index of encrypted project cards. Older projects have no card until
-- their next write. A reservation counts against quota but is never manageable.
create table bird.code_project_cards (
  id text primary key references bird.code_projects(id) on delete cascade,
  version bigint not null check (version > 0),
  body text not null check (length(body) between 40 and 8192)
);
alter table bird.code_project_cards enable row level security;
revoke all on bird.code_project_cards from public, anon, authenticated;

create function public.bird_code_account(op text, args jsonb)
returns jsonb language plpgsql security definer set search_path = ''
as $$
declare
  account text := args->>'owner';
  who uuid;
  project bird.code_projects;
  receipt jsonb;
begin
  if account is null or account !~ '^user:[0-9a-f-]{36}$' then
    raise exception 'not_found';
  end if;
  who := substr(account, 6)::uuid;
  if not exists (select 1 from auth.users u where u.id = who) then
    raise exception 'not_found';
  end if;
  if op = 'list' then
    return (select jsonb_build_object(
      'ok', true, 'count', count(*), 'bytes', coalesce(sum(p.size), 0),
      'pending', count(*) filter (where p.version = 0),
      'projects', coalesce(jsonb_agg(jsonb_build_object(
        'id', p.id, 'version', p.version, 'bytes', p.size, 'card', c.body,
        'key_id', p.key_id, 'updated', floor(extract(epoch from p.updated) * 1000)::bigint
      ) order by p.updated desc, p.id) filter (where p.version > 0), '[]'::jsonb))
      from bird.code_projects p left join bird.code_project_cards c on c.id=p.id and c.version=p.version
      where p.user_id=who and p.owner=account);
  end if;
  if op is null or op not in ('commit', 'remove') then
    raise exception 'bad_request';
  end if;
  select * into project from bird.code_projects p
    where p.id=args->>'id' and p.user_id=who and p.owner=account for update;
  if not found or (op='remove' and project.version=0) then
    return jsonb_build_object('ok', false, 'code', 'not_found');
  end if;
  if project.version is distinct from (args->>'version')::bigint then
    return jsonb_build_object('ok', false, 'code', 'conflict', 'version', project.version);
  end if;
  if op='remove' then
    delete from bird.code_projects where id=project.id;
    return jsonb_build_object('ok', true, 'path', project.path);
  end if;
  -- Keep the original version and project-size checks. Serialize the aggregate
  -- byte cap between simultaneous writes to different projects of this owner.
  perform pg_advisory_xact_lock(hashtext('bird_code:' || account));
  receipt := public.bird_code('commit', args - 'card' - 'owner');
  if receipt->'ok' = 'true'::jsonb then
    insert into bird.code_project_cards(id, version, body)
      values(project.id, (receipt->>'version')::bigint, args->>'card')
      on conflict (id) do update set version=excluded.version, body=excluded.body;
  end if;
  return receipt;
end;
$$;
revoke all on function public.bird_code_account(text, jsonb) from public, anon, authenticated;
grant execute on function public.bird_code_account(text, jsonb) to service_role;
