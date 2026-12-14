-- 1 credit = EUR 1 incl. VAT. An explicitly priced output may cost at most
-- EUR 0.178 per credit. Compare integers exactly, without rounding each image.
-- Leave omitted amounts at the historical 6x, including on a signed replay.
-- Published offers separately enforce the plan, portfolio and top-up margins.
do $migration$
declare
  target constant regprocedure := 'public.bird_cloud_usage(text,jsonb)'::regprocedure;
  -- SHA-256 of pg_proc.prosrc (UTF-8) from 20261214201000_birdcloud_image_rates.sql
  -- and of the same body after the single comparison below has been replaced.
  prior constant text := 'a4429ebf1feb70f932e5972be4d64282cec4f1d0f6e30adc8a01c03c733eeae1';
  revised constant text := 'a2e127cffd3d7dee36013b30bd7f7878b75c65011feed645e8d30da382654ffc';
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

  -- PostgreSQL supplies CREATE OR REPLACE for the existing function, retaining
  -- its identity, owner and exact ACL. Both products fit bigint under the
  -- original validation limits (14 digits for amount, 11 for cost).
  definition := pg_catalog.replace(definition, 'billed_images < 6 * image_cost',
                                  'billed_images * 89 < image_cost * 500');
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
