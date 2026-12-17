-- Pedidos anteriores continuam como retirada, sem taxa.
alter table public.customers
  add column phone text not null default '' check (phone = '' or phone ~ '^[1-9][0-9]{9,10}$');

alter table public.orders
  add column fulfillment text not null default 'pickup' check (fulfillment in ('pickup', 'delivery')),
  add column phone text not null default '' check (phone = '' or phone ~ '^[1-9][0-9]{9,10}$'),
  add column delivery_address text not null default '' check (length(delivery_address) <= 240),
  add column delivery_fee integer default 0 check (delivery_fee between 0 and 999999),
  add column latitude double precision check (latitude between -90 and 90),
  add column longitude double precision check (longitude between -180 and 180),
  add column location_consent_at timestamptz,
  add column location_version text,
  add constraint orders_delivery_fee_pending check (
    delivery_fee is not null or (fulfillment = 'delivery' and channel = 'counter' and paid_at is null)
  ),
  add constraint orders_pickup_without_address check (
    fulfillment = 'delivery' or (delivery_fee = 0 and delivery_address = '' and location_consent_at is null)
  ),
  add constraint orders_consented_position check (
    (latitude is null and longitude is null)
    or (latitude is not null and longitude is not null and fulfillment = 'delivery'
        and location_consent_at is not null and location_version is not null and collected_at is null)
  );

grant update (phone, delivery_address, delivery_fee, total, latitude, longitude)
  on public.orders to anon;
create index orders_location_expiry on public.orders (location_consent_at) where latitude is not null;

-- NULL representa uma taxa ainda a combinar. Zero representa entrega gratuita.
create table public.delivery_settings (
  sandbox boolean primary key,
  fee integer check (fee between 0 and 999999)
);
alter table public.delivery_settings enable row level security;
revoke all on public.delivery_settings from public, anon, authenticated;
grant select, insert, update on public.delivery_settings to anon;
create policy server_delivery_settings on public.delivery_settings for all to anon
  using (sandbox = (select emilio_private.api_mode()))
  with check (sandbox = (select emilio_private.api_mode()));
