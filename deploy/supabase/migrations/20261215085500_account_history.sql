-- Conversation history alone is a separate, explicit decision. Version 2 of
-- the sync consent is interpreted only while full sync remains undecided.
-- Leave bird_workspace and its grants intact so earlier clients still work.
create function public.bird_workspace_account(op text, uid uuid, args jsonb)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  st jsonb;
  previous text;
  decision text;
  renewed boolean := false;
begin
  args := coalesce(args, '{}'::jsonb);
  if op is null or op not in ('state', 'consent') or jsonb_typeof(args) <> 'object' then
    raise exception 'bad_request: workspace operation';
  end if;
  if args ? 'history' then
    decision := args->>'history';
    if op <> 'consent' or decision is null or decision not in ('yes', 'no')
        or args->>'sync' is not null or args ? 'footprint' then
      raise exception 'bad_request: history';
    end if;
  end if;

  -- The original RPC validates auth.users and creates the profile if necessary.
  -- Neither a device preference nor a memory decision can supply history consent.
  st := public.bird_workspace(op, uid, args - 'history');
  if decision is not null then
    -- Serialize concurrent choices on this account, including an older client's
    -- sync change or a wipe. Check again after waiting for the profile lock.
    perform 1 from bird.profiles p where p.id = uid for update;
    if not found then
      raise exception 'not_found: user';
    end if;
    st := public.bird_workspace('state', uid, '{}'::jsonb);
  end if;
  -- A fresh choice in account settings can enable history only after an
  -- explicit refusal of full sync. Stale clients cannot undo a later refusal.
  if decision = 'yes' and st->'sync_on' = 'false'::jsonb
      and args->>'history_after' = st->>'sync_decided' then
    update bird.profiles set sync_on = null where id = uid and sync_on is false;
    renewed := found;
    st := public.bird_workspace('state', uid, '{}'::jsonb);
  end if;
  if st->'sync_on' = 'null'::jsonb then
    select c.value into previous from bird.consents c
      where c.user_id = uid and c.kind = 'sync' and c.version = 2 and c.value in ('yes', 'no')
      order by c.n desc limit 1;
    if decision is not null and (renewed or decision is distinct from previous) then
      insert into bird.consents (user_id, kind, value, version) values (uid, 'sync', decision, 2);
      previous := decision;
    end if;
  end if;
  return st || jsonb_build_object('history_on', previous = 'yes');
end;
$$;
revoke all on function public.bird_workspace_account(text, uuid, jsonb) from public, anon, authenticated;
grant execute on function public.bird_workspace_account(text, uuid, jsonb) to service_role;
