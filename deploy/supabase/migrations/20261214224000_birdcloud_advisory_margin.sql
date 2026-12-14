-- Margin is advisory. Preserve the exact positive image debit supplied by
-- the server even when it is below cost. Unknown-only receipts stay at zero.
-- Leave omitted amounts at the historical 6x for replay compatibility.
-- bird_cloud_pricing already accepts independent positive text and cache rates.
do $migration$
declare
  target constant regprocedure := 'public.bird_cloud_usage(text,jsonb)'::regprocedure;
  -- SHA-256 of pg_proc.prosrc (UTF-8) immediately after 20261214223000 and after this change.
  prior constant text := 'a2e127cffd3d7dee36013b30bd7f7878b75c65011feed645e8d30da382654ffc';
  revised constant text := '1113d9ed3e639c67c2bec62f2ba97ee2bc304796802d5309779dced75c98470c';
  fingerprint text;
  definition text;
  original_owner oid;
  original_acl aclitem[];
begin
  select pg_catalog.encode(pg_catalog.sha256(pg_catalog.convert_to(f.prosrc, 'UTF8')), 'hex'),
         pg_catalog.pg_get_functiondef(f.oid), f.proowner, f.proacl
    into fingerprint, definition, original_owner, original_acl
    from pg_catalog.pg_proc f join pg_catalog.pg_language l on l.oid = f.prolang
   where f.oid = target and l.lanname = 'plpgsql' and f.prokind = 'f'
     and f.proargnames = array['op','p'] and f.pronargdefaults = 0
     and f.prorettype = 'jsonb'::regtype and not f.proretset and not f.proisstrict
     and f.prosecdef and f.proconfig = array['search_path=""']
     and f.provolatile = 'v' and f.proparallel = 'u' and not f.proleakproof;

  if fingerprint = revised then return; end if;
  if fingerprint is distinct from prior then
    raise exception 'Unexpected bird_cloud_usage definition. Review the installed migration first.';
  end if;

  definition := pg_catalog.replace(definition,
    'billed_images * 89 < image_cost * 500 or (image_cost = 0 and billed_images <> 0)',
    '(image_cost = 0) <> (billed_images = 0)');
  execute definition;
  if not exists (
    select from pg_catalog.pg_proc f
     where f.oid = target and f.proowner = original_owner and f.proacl is not distinct from original_acl
       and pg_catalog.pg_get_functiondef(f.oid) = definition
       and pg_catalog.encode(pg_catalog.sha256(pg_catalog.convert_to(f.prosrc, 'UTF8')), 'hex') = revised
  ) then
    raise exception 'Unexpected bird_cloud_usage migration result or changed privileges.';
  end if;
end;
$migration$;
