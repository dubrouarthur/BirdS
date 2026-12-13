-- Bird seals the grant before approval. Only a challenge digest, ciphertext and
-- approval time cross this boundary. NULL ciphertext is a replay marker.
create schema if not exists bird;

create table if not exists bird.office_pairing (
  digest text collate "C" primary key check (digest ~ '^[0-9a-f]{64}$'),
  ciphertext text check (char_length(ciphertext) between 1 and 2048),
  approved_at timestamptz not null default clock_timestamp()
);
create index if not exists office_pairing_age on bird.office_pairing (approved_at);
alter table bird.office_pairing enable row level security;
revoke all on bird.office_pairing from public, anon, authenticated, service_role;

create or replace function public.bird_office_pair(op text, challenge text, sealed text)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  pairing bird.office_pairing;
begin
  if challenge is null or challenge collate "C" !~ '^[0-9a-f]{64}$' then
    raise exception 'bad_request';
  end if;

  if op = 'approve' then
    if sealed is null or char_length(sealed) not between 1 and 2048 or sealed !~ '[^[:space:]]' then
      raise exception 'bad_request';
    end if;
    delete from bird.office_pairing where approved_at <= statement_timestamp() - interval '10 minutes';
    insert into bird.office_pairing (digest, ciphertext) values (challenge, sealed)
      on conflict (digest) do nothing;
    if found then
      return '{"status":"approved"}'::jsonb;
    end if;
    return '{"status":"used"}'::jsonb;
  end if;

  if op is distinct from 'take' or sealed is not null then
    raise exception 'bad_request';
  end if;

  -- Concurrent instances serialize on this row. Polling an unknown challenge
  -- creates nothing. Check wall time after the lock, including any wait.
  select * into pairing from bird.office_pairing where digest = challenge for update;
  if not found then
    return '{"status":"pending"}'::jsonb;
  end if;
  if pairing.ciphertext is null then
    return '{"status":"used"}'::jsonb;
  end if;
  update bird.office_pairing set ciphertext = null where digest = challenge;
  if pairing.approved_at <= clock_timestamp() - interval '3 minutes' then
    return '{"status":"used"}'::jsonb;
  end if;
  return jsonb_build_object('status', 'ready', 'sealed', pairing.ciphertext);
end;
$$;

revoke all on function public.bird_office_pair(text, text, text) from public, anon, authenticated;
grant execute on function public.bird_office_pair(text, text, text) to service_role;
