-- No profile rewrite or synthetic consent. Old false footprint values might
-- represent refusals, so only profiles created after this migration inherit.
alter table bird.profiles add column footprint_set boolean;
alter table bird.profiles alter column footprint_set set default false;

-- Capture an explicit choice even from a server still using the older RPC.
create function bird.mark_footprint_choice() returns trigger
language plpgsql set search_path = '' as $$
begin
  new.footprint_set := true;
  return new;
end;
$$;
revoke all on function bird.mark_footprint_choice() from public, anon, authenticated;
create trigger bird_footprint_choice before update of footprint_sync on bird.profiles
  for each row execute function bird.mark_footprint_choice();

create function public.bird_workspace_sync(op text, uid uuid, args jsonb)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  p bird.profiles;
  st jsonb;
  deferred boolean;
  history text;
  automatic boolean;
begin
  args := coalesce(args, '{}'::jsonb);
  if op is null or op not in ('state','consent','wipe','put','flags','delete','prefs_put','proj_put','proj_delete')
      or jsonb_typeof(args) <> 'object' then
    raise exception 'bad_request: workspace operation';
  end if;

  if op = 'state' then
    st := public.bird_workspace_account(op, uid, args);
    select * into strict p from bird.profiles where id = uid;
  else
    -- A consent change, wipe or write must be ordered on the same account.
    select * into p from bird.profiles where id = uid for update;
    if not found then
      perform public.bird_workspace('state', uid, '{}'::jsonb);
      select * into strict p from bird.profiles where id = uid for update;
    end if;
  end if;

  -- A wipe is always allowed, even when sync is off. Take the profile lock
  -- before deleting rows so a pending write cannot recreate erased data.
  if op = 'wipe' then
    return public.bird_workspace(op, uid, args - '_sync_guard');
  end if;

  -- ws_asked counted both sync and memory reminders. Preserve any sync
  -- deferral, including old records with an unexplained nonzero count.
  select coalesce(bool_or(c.kind = 'sync'), false)
         or p.ws_asked > count(*) filter (where c.kind = 'memory')
    into deferred from bird.consents c where c.user_id = uid and c.value = 'later';

  if op <> 'state' then
    if p.sync_on is null then
      select c.value into history from bird.consents c
        where c.user_id = uid and c.kind = 'sync' and c.version = 2 and c.value in ('yes','no')
        order by c.n desc limit 1;
    end if;
    automatic := p.sync_on is null and p.sync_decided is null and history is null
                 and not deferred and p.ws_asked >= 0;

    if op = 'consent' then
      if (args->>'sync' = 'no' or args->>'history' = 'no') and (automatic or history = 'yes') then
        -- bird_workspace already handles explicit full sync -> off.
        update bird.profiles set ws_epoch = ws_epoch + 1 where id = uid;
      end if;
      if args->>'history' = 'yes' and args ? 'history_after' then
        if p.sync_on is null then
          -- A request from a tab showing a superseded full decision.
          args := args - 'history';
        elsif p.sync_on and args->>'history_after' = (to_jsonb(p)->>'sync_decided') then
          -- Full -> history only. The previous RPC already handles off -> history.
          update bird.profiles set sync_on = null where id = uid;
          insert into bird.consents (user_id,kind,value,version) values (uid,'sync','yes',2);
        end if;
      end if;
      st := public.bird_workspace_account(op, uid, args);
      if args ? 'footprint' then p.footprint_set := true; end if;
      if args->>'sync' = 'later' or ((args->>'later')::boolean and args->>'memory' is distinct from 'later') then
        deferred := true;
      end if;
    else
      if not coalesce(p.sync_on or automatic, false)
          and not (op in ('put','flags','delete') and history is not distinct from 'yes') then
        raise exception 'no_consent';
      end if;
      if op = 'prefs_put' and (args->>'_with_footprint')::boolean
          and p.footprint_set is not false and not p.footprint_sync then
        raise exception 'no_consent';
      end if;
      args := args - '_sync_guard' - '_with_footprint';
      if op in ('proj_put','proj_delete') then
        return public.bird_projects(op, uid, args);
      end if;
      return public.bird_workspace(op, uid, args);
    end if;
  end if;
  return st || jsonb_build_object('sync_deferred', deferred, 'footprint_set', p.footprint_set);
end;
$$;
revoke all on function public.bird_workspace_sync(text, uuid, jsonb) from public, anon, authenticated;
grant execute on function public.bird_workspace_sync(text, uuid, jsonb) to service_role;
