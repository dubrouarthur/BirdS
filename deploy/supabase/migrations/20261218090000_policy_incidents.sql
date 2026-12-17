-- Bird: the usage-policy incidents (birds/harness/policy.py, birds/web/policy_turn.py, birds/web/incidents.py), read
-- by the team in the console (/admin, tab « Incidents », docs/ADMIN.md).
--
-- A row is written when Bird refuses a request that goes against its usage policy: an attempt to subvert Bird itself
-- ('attack'), or one of the two requests without any exception ('child_exploitation', 'severe_weapons': the 'grave'
-- tier). What is stored, nothing more: the category, the surface (chat, API, Microsoft 365, a message sent to a
-- running task), the mode, which detector decided, the language, and who: an account id (never the e-mail: the
-- console reads it with bird_admin_email), an API key id, or a visitor's daily fingerprint (an HMAC that changes every
-- day, cleared after 48 hours as the privacy page promises). For the grave tier only, a short excerpt of the request
-- (400 characters at most, credentials redacted) sealed by Bird's server (AES-256-GCM, BIRD_DATA_KEY, kind
-- « incident »): the database alone cannot read it. No IP address, no conversation, never the excerpt of an attack.
--
-- Retention, applied on every write and by op 'purge': rows 90 days, the excerpt 30 days, the visitor fingerprint 48 h,
-- the dedupe key (an HMAC of who) 2 hours.
-- Deleting an account keeps the record anonymised (on delete set null).
--
-- Same conventions as 0017_contact_messages.sql: private schema `bird`, row level security ON and no policy for anon
-- or authenticated (no browser ever reads this table), one security-definer entry point with an empty search_path,
-- executable by service_role only. Idempotent. Written for review: never applied by the agent that wrote it.
create schema if not exists bird;

create table if not exists bird.policy_incidents (
  id uuid primary key default gen_random_uuid(),
  created_at timestamptz not null default now(),
  category text not null check (category in ('attack', 'child_exploitation', 'severe_weapons')),
  severity text not null check (severity in ('notice', 'grave')),
  surface text not null check (surface in ('chat', 'api', 'ms365', 'steer', 'note')),
  mode text not null check (mode in ('server', 'user', 'demo')),
  detector text not null check (detector in ('model', 'net')),
  lang text not null default 'fr' check (lang in ('fr', 'en')),
  user_id uuid references auth.users (id) on delete set null,
  api_key_id uuid,  -- no foreign key: the API tables (0006) may not be applied
  visitor text check (visitor is null or visitor ~ '^[0-9a-f]{16}$'),
  subject text check (subject is null or subject ~ '^[0-9a-f]{32}$'),  -- HMAC of who, for the hourly dedupe only
  hits int not null default 1 check (hits >= 1),
  key_id text check (key_id is null or key_id ~ '^[a-z0-9]{1,8}$'),
  excerpt bytea check (excerpt is null or octet_length(excerpt) < 8192),
  status text not null default 'open' check (status in ('open', 'reviewed', 'actioned', 'dismissed')),
  reviewed_at timestamptz,
  mailed_at timestamptz,
  check ((severity = 'grave') = (category in ('child_exploitation', 'severe_weapons'))),
  check (excerpt is null or (severity = 'grave' and key_id is not null))
);

create index if not exists policy_incidents_created on bird.policy_incidents (created_at desc);
create index if not exists policy_incidents_user on bird.policy_incidents (user_id);
create index if not exists policy_incidents_subject on bird.policy_incidents (subject, category, created_at desc);

alter table bird.policy_incidents enable row level security;
revoke all on bird.policy_incidents from public, anon, authenticated;

-- op 'add'     args {id, category, severity, surface, mode, detector, lang, user_id?, api_key_id?, visitor?, subject?,
--                    key_id?, excerpt? (base64)}
--                -> {"ok": true, "id", "hits", "new"}  (the same subject and category within the hour: hits + 1, the
--                   first row's id; purges first)
-- op 'mailed'  args {id}                  -> {"ok": bool}
-- op 'list'    args {lim, off, status?, category?} -> {"available": true, "total", "open", "open_grave", "rows": [...]}
--                (never the excerpt itself: "has_excerpt")
-- op 'excerpt' args {id}                  -> {"ok": bool, "key_id", "excerpt" (base64), "user_id"}  (sealed: the server
--                opens it on an explicit click in the console)
-- op 'count'   args {}                    -> {"open", "open_grave"}
-- op 'review'  args {id, status}          -> {"ok": bool}
-- op 'purge'   args {}                    -> {"deleted", "visitors", "excerpts"}
create or replace function public.bird_incident(op text, args jsonb)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_id uuid;
  v_found uuid;
  v_category text;
  v_severity text;
  v_subject text;
  v_status text;
  v_hits int;
  v_lim int;
  v_off int;
  v_deleted int;
  v_visitors int;
  v_excerpts int;
  n int;
begin
  args := coalesce(args, '{}'::jsonb);
  if op in ('add', 'purge') then
    delete from bird.policy_incidents where created_at < now() - interval '90 days';
    get diagnostics v_deleted = row_count;
    update bird.policy_incidents set visitor = null
     where visitor is not null and created_at < now() - interval '48 hours';
    get diagnostics v_visitors = row_count;
    -- the dedupe key serves one hour: it never outlives two
    update bird.policy_incidents set subject = null
     where subject is not null and created_at < now() - interval '2 hours';
    update bird.policy_incidents set excerpt = null, key_id = null
     where excerpt is not null and created_at < now() - interval '30 days';
    get diagnostics v_excerpts = row_count;
    if op = 'purge' then
      return jsonb_build_object('deleted', v_deleted, 'visitors', v_visitors, 'excerpts', v_excerpts);
    end if;
    v_id := (args->>'id')::uuid;
    v_category := args->>'category';
    v_severity := case when v_category in ('child_exploitation', 'severe_weapons') then 'grave' else 'notice' end;
    if v_id is null or v_category not in ('attack', 'child_exploitation', 'severe_weapons')
       or coalesce(args->>'severity', v_severity) <> v_severity then
      raise exception 'bad incident';
    end if;
    v_subject := nullif(args->>'subject', '');
    if v_subject is not null then
      -- one writer per subject and category: two refusals in the same second never make two rows
      perform pg_advisory_xact_lock(hashtext('bird_incident|' || v_subject || '|' || v_category));
      select i.id into v_found
        from bird.policy_incidents i
       where i.subject = v_subject and i.category = v_category and i.created_at > now() - interval '1 hour'
       order by i.created_at desc
       limit 1;
      if v_found is not null then
        update bird.policy_incidents set hits = hits + 1 where id = v_found returning hits into v_hits;
        return jsonb_build_object('ok', true, 'id', v_found, 'hits', v_hits, 'new', false);
      end if;
    end if;
    insert into bird.policy_incidents (id, category, severity, surface, mode, detector, lang, user_id, api_key_id,
                                       visitor, subject, key_id, excerpt)
    values (v_id, v_category, v_severity, args->>'surface', args->>'mode', args->>'detector',
            case when args->>'lang' = 'en' then 'en' else 'fr' end,
            nullif(args->>'user_id', '')::uuid, nullif(args->>'api_key_id', '')::uuid, nullif(args->>'visitor', ''),
            v_subject,
            case when v_severity = 'grave' then nullif(args->>'key_id', '') end,
            case when v_severity = 'grave' and nullif(args->>'excerpt', '') is not null
                 then decode(args->>'excerpt', 'base64') end);
    return jsonb_build_object('ok', true, 'id', v_id, 'hits', 1, 'new', true);
  elsif op = 'mailed' then
    update bird.policy_incidents set mailed_at = coalesce(mailed_at, now()) where id = (args->>'id')::uuid;
    get diagnostics n = row_count;
    return jsonb_build_object('ok', n = 1);
  elsif op = 'list' then
    v_lim := least(greatest(coalesce((args->>'lim')::int, 50), 1), 200);
    v_off := greatest(coalesce((args->>'off')::int, 0), 0);
    v_status := nullif(args->>'status', '');
    v_category := nullif(args->>'category', '');
    return jsonb_build_object(
      'available', true,
      'total', (select count(*) from bird.policy_incidents i
                 where (v_status is null or i.status = v_status) and (v_category is null or i.category = v_category)),
      'open', (select count(*) from bird.policy_incidents i where i.status = 'open'),
      'open_grave', (select count(*) from bird.policy_incidents i where i.status = 'open' and i.severity = 'grave'),
      'rows', coalesce((
        select jsonb_agg(to_jsonb(r) order by r.created_at desc)
          from (select i.id, i.created_at, i.category, i.severity, i.surface, i.mode, i.detector, i.lang, i.user_id,
                       i.api_key_id, i.visitor is not null as has_visitor, i.hits, i.excerpt is not null as has_excerpt,
                       i.status, i.reviewed_at, i.mailed_at
                  from bird.policy_incidents i
                 where (v_status is null or i.status = v_status) and (v_category is null or i.category = v_category)
                 order by i.created_at desc
                 limit v_lim offset v_off) r
      ), '[]'::jsonb));
  elsif op = 'excerpt' then
    return coalesce((
      select jsonb_build_object('ok', true, 'key_id', i.key_id, 'excerpt', encode(i.excerpt, 'base64'),
                                'user_id', i.user_id)
        from bird.policy_incidents i
       where i.id = (args->>'id')::uuid and i.excerpt is not null
    ), jsonb_build_object('ok', false));
  elsif op = 'count' then
    return jsonb_build_object(
      'open', (select count(*) from bird.policy_incidents where status = 'open'),
      'open_grave', (select count(*) from bird.policy_incidents where status = 'open' and severity = 'grave'));
  elsif op = 'review' then
    v_status := args->>'status';
    if v_status not in ('open', 'reviewed', 'actioned', 'dismissed') then
      raise exception 'bad status';
    end if;
    update bird.policy_incidents
       set status = v_status, reviewed_at = case when v_status = 'open' then null else now() end
     where id = (args->>'id')::uuid;
    get diagnostics n = row_count;
    return jsonb_build_object('ok', n = 1);
  end if;
  raise exception 'bad op';
end;
$$;

revoke all on function public.bird_incident(text, jsonb) from public, anon, authenticated;
grant execute on function public.bird_incident(text, jsonb) to service_role;
