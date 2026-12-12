-- Bird AI Studio, « Cas d'usage » (birds/web/studio/cases_store.py, docs/STUDIO_WORKFLOWS.md § 13): a signed-in
-- person's use cases (the cadrage, the link to the POC agent, the evaluation set) and their evaluation runs.
--
-- What is stored:
--   - studio.use_cases: the use case's id, its version (lost update: a save names the version it started from) and
--     dates in clear; its body (the cadrage describes internal projects) SEALED by Bird's server (AES-256-GCM,
--     BIRD_DATA_KEY, kept out of this database, the associated data binding the owner, the kind and the id), like the
--     synced projects of 0013. 30 use cases per person.
--   - studio.eval_runs: per run, the agent's id and version and the FIGURES only (pass rates, latencies, Wh, tokens,
--     agreement: never an output, never a word of a case) in clear for the dashboard; the grades (each criterion's
--     status and its quoted evidence) sealed. The 50 latest runs per use case are kept.
-- Deleting a use case deletes its runs (cascade); deleting the account cascades (auth.users) and bird_forget
-- (redefined by 0025) removes the rows first.
--
-- Same conventions as 0003_studio/0019: schema `studio`, row level security ON and no policy (no browser reads these
-- tables: the page goes through Bird's server), `revoke all` for the client roles, one security-definer entry point
-- with an empty search_path, executable by service_role only. bytea crosses JSON as base64. Idempotent.
create schema if not exists studio;

create table if not exists studio.use_cases (
  owner uuid not null references auth.users (id) on delete cascade,
  id text not null check (id ~ '^uc-[a-z0-9]{8,24}$'),
  key_id text not null check (key_id ~ '^[a-z0-9]{1,8}$'),
  body_sealed bytea not null check (octet_length(body_sealed) < 300000),
  version integer not null default 1 check (version >= 1),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  primary key (owner, id)
);

create table if not exists studio.eval_runs (
  owner uuid not null,
  case_id text not null,
  run_id text not null check (run_id ~ '^r-[a-z0-9]{8,24}$'),
  agent_id text check (agent_id is null or agent_id ~ '^[A-Za-z0-9_-]{6,64}$'),
  agent_version integer not null default 0 check (agent_version >= 0),
  metrics jsonb not null default '{}'::jsonb check (octet_length(metrics::text) < 64000),
  key_id text not null check (key_id ~ '^[a-z0-9]{1,8}$'),
  grades_sealed bytea not null check (octet_length(grades_sealed) < 400000),
  created_at timestamptz not null default now(),
  primary key (owner, case_id, run_id),
  foreign key (owner, case_id) references studio.use_cases (owner, id) on delete cascade
);
create index if not exists eval_runs_case on studio.eval_runs (owner, case_id, created_at desc);

alter table studio.use_cases enable row level security;
alter table studio.eval_runs enable row level security;
revoke all on studio.use_cases from public, anon, authenticated;
revoke all on studio.eval_runs from public, anon, authenticated;

-- ops (owner: the account the server authenticated):
--   list      {}                                        -> {items: [{id, key_id, body, version, updated}]}
--   get       {id}                                      -> {id, key_id, body, version, updated} | not_found
--   put       {id, key_id, body, expected_version?}     -> {ok, version} | limit_cases | version_conflict
--   delete    {id}                                      -> {ok}
--   runs_list {case_id}                                 -> {items: [{run_id, agent_id, agent_version, metrics, key_id, grades}]}
--   run_put   {case_id, run_id, agent_id, agent_version, metrics, key_id, grades} -> {ok} | not_found
--   wipe      {}                                        -> {ok}
create or replace function public.bird_studio_cases(op text, owner uuid, args jsonb)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  r studio.use_cases;
  v_n integer;
  v_version integer;
begin
  args := coalesce(args, '{}'::jsonb);
  if owner is null or op not in ('list', 'get', 'put', 'delete', 'runs_list', 'run_put', 'wipe') then
    raise exception 'bad_request';
  end if;

  if op = 'list' then
    return jsonb_build_object('items', coalesce((
      select jsonb_agg(jsonb_build_object('id', u.id, 'key_id', u.key_id, 'body', encode(u.body_sealed, 'base64'),
               'version', u.version, 'updated', extract(epoch from u.updated_at)) order by u.updated_at desc)
        from studio.use_cases u where u.owner = bird_studio_cases.owner), '[]'::jsonb));
  end if;

  if op = 'get' then
    select * into r from studio.use_cases u where u.owner = bird_studio_cases.owner and u.id = args->>'id';
    if not found then
      raise exception 'not_found';
    end if;
    return jsonb_build_object('id', r.id, 'key_id', r.key_id, 'body', encode(r.body_sealed, 'base64'),
      'version', r.version, 'updated', extract(epoch from r.updated_at));
  end if;

  if op = 'put' then
    if coalesce(args->>'id', '') !~ '^uc-[a-z0-9]{8,24}$' then
      raise exception 'bad_request';
    end if;
    select * into r from studio.use_cases u where u.owner = bird_studio_cases.owner and u.id = args->>'id' for update;
    if not found then
      select count(*) into v_n from studio.use_cases u where u.owner = bird_studio_cases.owner;
      if v_n >= 30 then
        raise exception 'limit_cases';
      end if;
      insert into studio.use_cases (owner, id, key_id, body_sealed)
      values (bird_studio_cases.owner, args->>'id', args->>'key_id', decode(args->>'body', 'base64'));
      return jsonb_build_object('ok', true, 'version', 1);
    end if;
    if args ? 'expected_version' and args->'expected_version' <> 'null'::jsonb
       and (args->>'expected_version')::integer <> r.version then
      raise exception 'version_conflict';
    end if;
    update studio.use_cases u set key_id = args->>'key_id', body_sealed = decode(args->>'body', 'base64'),
           version = u.version + 1, updated_at = now()
     where u.owner = bird_studio_cases.owner and u.id = r.id
    returning u.version into v_version;
    return jsonb_build_object('ok', true, 'version', v_version);
  end if;

  if op = 'delete' then
    delete from studio.use_cases u where u.owner = bird_studio_cases.owner and u.id = args->>'id';
    return jsonb_build_object('ok', true);
  end if;

  if op = 'runs_list' then
    return jsonb_build_object('items', coalesce((
      select jsonb_agg(jsonb_build_object('run_id', e.run_id, 'agent_id', e.agent_id, 'agent_version', e.agent_version,
               'metrics', e.metrics, 'key_id', e.key_id, 'grades', encode(e.grades_sealed, 'base64'),
               'created', extract(epoch from e.created_at)) order by e.created_at desc)
        from studio.eval_runs e where e.owner = bird_studio_cases.owner and e.case_id = args->>'case_id'), '[]'::jsonb));
  end if;

  if op = 'run_put' then
    perform 1 from studio.use_cases u where u.owner = bird_studio_cases.owner and u.id = args->>'case_id';
    if not found then
      raise exception 'not_found';
    end if;
    insert into studio.eval_runs (owner, case_id, run_id, agent_id, agent_version, metrics, key_id, grades_sealed)
    values (bird_studio_cases.owner, args->>'case_id', args->>'run_id', nullif(args->>'agent_id', ''),
            coalesce((args->>'agent_version')::integer, 0), coalesce(args->'metrics', '{}'::jsonb), args->>'key_id',
            decode(args->>'grades', 'base64'))
    on conflict on constraint eval_runs_pkey do update
      set metrics = excluded.metrics, key_id = excluded.key_id, grades_sealed = excluded.grades_sealed;
    -- the 50 latest runs of the use case are kept
    delete from studio.eval_runs e where e.owner = bird_studio_cases.owner and e.case_id = args->>'case_id'
      and e.run_id not in (select x.run_id from studio.eval_runs x where x.owner = bird_studio_cases.owner
                             and x.case_id = args->>'case_id' order by x.created_at desc limit 50);
    return jsonb_build_object('ok', true);
  end if;

  -- wipe
  delete from studio.use_cases u where u.owner = bird_studio_cases.owner;
  return jsonb_build_object('ok', true);
end;
$$;

revoke all on function public.bird_studio_cases(text, uuid, jsonb) from public, anon, authenticated;
grant execute on function public.bird_studio_cases(text, uuid, jsonb) to service_role;
