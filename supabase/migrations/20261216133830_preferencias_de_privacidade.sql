-- Uma linha por decisão. O identificador do navegador só aparece aqui como hash.
create table public.privacy_choices (
  id bigint generated always as identity primary key,
  sandbox boolean not null,
  browser_hash text not null check (browser_hash ~ '^[0-9a-f]{64}$'),
  version text not null check (length(version) between 1 and 32),
  source text not null check (source in ('notice', 'settings', 'profile', 'checkout')),
  profile boolean not null,
  history boolean not null,
  created_at timestamptz not null default now(),
  expires_at timestamptz not null default (now() + interval '180 days')
);
create index privacy_choices_browser on public.privacy_choices (sandbox, browser_hash, id desc);
create index privacy_choices_expiration on public.privacy_choices (expires_at);
alter table public.privacy_choices enable row level security;
revoke all on public.privacy_choices from public, anon, authenticated;
grant select, delete on public.privacy_choices to anon;
grant insert (sandbox, browser_hash, version, source, profile, history) on public.privacy_choices to anon;

create policy server_read_choices on public.privacy_choices for select to anon
  using (sandbox = (select emilio_private.api_mode()));
create policy server_record_choices on public.privacy_choices for insert to anon
  with check (sandbox = (select emilio_private.api_mode()));
create policy server_expire_choices on public.privacy_choices for delete to anon
  using (sandbox = (select emilio_private.api_mode()) and expires_at <= now());
