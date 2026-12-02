-- Bird: webinar sign-ups from the « À propos » site (birds/web/webinar.py, docs/WEBINAR.md). Applied on the Bird
-- project on 02/12/2026. Private schema, row level security on and no policy: only the server's secret key
-- (service_role) may write, through public.bird_webinar_register; nothing is readable with a publishable key.
-- One row per (webinar, email); a second sign-up updates the name and keeps the first date.
create schema if not exists bird;

create table if not exists bird.webinar_registrations (
  id uuid primary key default gen_random_uuid(),
  webinar text not null default 'lancement' check (char_length(webinar) between 1 and 60),
  email text not null check (char_length(email) between 3 and 254 and email = lower(email)),
  name text check (name is null or char_length(name) <= 120),
  organisation text check (organisation is null or char_length(organisation) <= 160),
  lang text not null default 'fr' check (lang in ('fr', 'en')),
  consent_at timestamptz not null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (webinar, email)
);

alter table bird.webinar_registrations enable row level security;
revoke all on schema bird from public, anon, authenticated;
revoke all on all tables in schema bird from public, anon, authenticated;

create or replace function public.bird_webinar_register(reg jsonb)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_email text := lower(btrim(coalesce(reg->>'email', '')));
  v_webinar text := coalesce(nullif(btrim(reg->>'webinar'), ''), 'lancement');
  v_name text := nullif(btrim(coalesce(reg->>'name', '')), '');
  v_org text := nullif(btrim(coalesce(reg->>'organisation', '')), '');
  v_lang text := case when reg->>'lang' = 'en' then 'en' else 'fr' end;
  v_new boolean;
begin
  if v_email !~ '^[^@\s]+@[^@\s]+\.[^@\s]+$' or char_length(v_email) > 254 then
    raise exception 'bad email';
  end if;
  if coalesce((reg->>'consent')::boolean, false) is not true then
    raise exception 'no consent';
  end if;
  insert into bird.webinar_registrations as r (webinar, email, name, organisation, lang, consent_at)
  values (v_webinar, v_email, left(v_name, 120), left(v_org, 160), v_lang, now())
  on conflict (webinar, email) do update
    set name = coalesce(excluded.name, r.name),
        organisation = coalesce(excluded.organisation, r.organisation),
        lang = excluded.lang,
        updated_at = now()
  returning (xmax = 0) into v_new;
  return jsonb_build_object('ok', true, 'new', v_new);
end;
$$;

revoke all on function public.bird_webinar_register(jsonb) from public, anon, authenticated;
grant execute on function public.bird_webinar_register(jsonb) to service_role;
