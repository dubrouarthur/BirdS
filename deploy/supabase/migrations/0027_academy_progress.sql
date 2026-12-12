-- Academy uses the same auth.users account as chat. A read never creates a row.
-- Keep only lesson marks and signed pass receipts, never answers or a named certificate.
-- Reset clears the entire snapshot. Keep the two counters so a stale tab cannot restore it.
create schema if not exists bird;
create table if not exists bird.academy_progress (
  user_id uuid primary key references auth.users (id) on delete cascade,
  rev bigint not null default 0 check (rev >= 0),
  epoch bigint not null default 0 check (epoch between 0 and rev),
  progress jsonb check (progress is null or (
    jsonb_typeof(progress) = 'object'
    and progress ?& array['v','seen','done','receipts','exam']
    and progress - array['v','seen','done','receipts','exam'] = '{}'::jsonb
    and progress @> '{"v":1}'
    and jsonb_typeof(progress->'seen') = 'object'
    and jsonb_typeof(progress->'done') = 'array'
    and jsonb_typeof(progress->'receipts') = 'object'
    and jsonb_typeof(progress->'exam') = 'string'
    and octet_length(progress::text) <= 16384
  ))
);

-- This RPC uses the calling role's privileges. Only the server can read or mutate this table.
alter table bird.academy_progress enable row level security;
revoke all on bird.academy_progress from public, anon, authenticated;
grant usage on schema bird to service_role;
grant select, insert, update on bird.academy_progress to service_role;
drop policy if exists academy_server on bird.academy_progress;
create policy academy_server on bird.academy_progress to service_role using (true) with check (true);

create or replace function public.bird_academy_progress(
  p_uid uuid, p_op text, p_rev bigint, p_epoch bigint, p_progress jsonb
) returns jsonb language plpgsql security invoker set search_path = ''
as $$
declare
  snapshot bird.academy_progress%rowtype;
  stale boolean := false;
begin
  if p_uid is null or p_op is null or p_op not in ('get', 'put', 'delete') then
    raise exception 'invalid academy operation';
  end if;
  if p_op = 'get' then
    select * into snapshot from bird.academy_progress where user_id = p_uid;
  else
    if p_rev is null or p_epoch is null or p_rev < 0 or p_epoch < 0
       or (p_op = 'put') <> (p_progress is not null) then
      raise exception 'invalid academy write';
    end if;
    -- Serialize concurrent first writes as well as updates. A reset on an untouched
    -- account must advance the epoch, even if a different device is still offline.
    if p_rev = 0 and p_epoch = 0 then
      insert into bird.academy_progress (user_id) values (p_uid) on conflict do nothing;
    end if;
    select * into snapshot from bird.academy_progress where user_id = p_uid for update;
    if snapshot.rev is distinct from p_rev or snapshot.epoch is distinct from p_epoch then
      stale := true;
    else
      update bird.academy_progress
         set rev = rev + 1,
             epoch = epoch + case when p_op = 'delete' then 1 else 0 end,
             progress = p_progress
       where user_id = p_uid returning * into snapshot;
    end if;
  end if;
  return jsonb_build_object('conflict', stale, 'rev', coalesce(snapshot.rev, 0),
                            'epoch', coalesce(snapshot.epoch, 0), 'progress', snapshot.progress);
end;
$$;
revoke all on function public.bird_academy_progress(uuid,text,bigint,bigint,jsonb) from public, anon, authenticated;
grant execute on function public.bird_academy_progress(uuid,text,bigint,bigint,jsonb) to service_role;
notify pgrst, 'reload schema';
