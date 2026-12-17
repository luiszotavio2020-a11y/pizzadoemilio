-- Cadastrar credenciais separadas na mesma janela da atualização. Uma chave
-- anterior, sem ambiente atribuído, permanece guardada e sem acesso à API.
alter table emilio_private.server_keys add column sandbox boolean;
revoke all on emilio_private.server_keys from public, anon, authenticated;

-- A função pertence ao proprietário da tabela. Não expor emilio_private na Data API.
-- Nunca devolver o resumo criptográfico ou aceitar uma chave de outro ambiente.
create or replace function emilio_private.api_mode() returns boolean
language sql stable security definer set search_path = ''
as $$
  with request as (
    select nullif(current_setting('request.headers', true), '')::json as h
  )
  select k.sandbox
  from emilio_private.server_keys k, request
  where k.digest = sha256(convert_to(nullif(h->>'x-emilio-secret', ''), 'UTF8'))
    and k.sandbox = case h->>'x-emilio-mode'
      when 'sandbox' then true when 'live' then false end
$$;
revoke all on function emilio_private.api_mode() from public, anon, authenticated;
grant execute on function emilio_private.api_mode() to anon;

-- Uma venda nova começa pendente. O servidor não fornece número sequencial,
-- datas de pagamento/entrega, identificadores financeiros ou URL no INSERT.
revoke insert on public.orders from anon;
grant insert (id, request_id, fingerprint, sandbox, name, method, channel, provider,
              items, total, change_for, fulfillment, phone, delivery_address, delivery_fee,
              latitude, longitude, location_consent_at, location_version)
    on public.orders to anon;

create function emilio_private.guard_order() returns trigger
language plpgsql security invoker set search_path = ''
as $$
begin
  -- Taxa em aberto só pode ser definida uma vez. Preservar o subtotal da loja.
  if (new.delivery_fee, new.total) is distinct from (old.delivery_fee, old.total)
     and (old.delivery_fee is not null or old.paid_at is not null or new.delivery_fee is null
          or new.total <> old.total + new.delivery_fee or new.paid_at is not null) then
    raise exception 'Alteração de total não permitida';
  end if;

  if (new.checkout_url, new.checkout_id, new.collector_id) is distinct from
     (old.checkout_url, old.checkout_id, old.collector_id)
     and (old.channel <> 'online' or old.checkout_url is not null or old.paid_at is not null
          or new.checkout_url is null or new.checkout_url not like 'https://%'
          or new.paid_at is not null
          or not ((old.provider = 'PagBank' and new.checkout_id is not null and new.collector_id is null)
               or (old.provider = 'Mercado Pago' and new.collector_id is not null and new.checkout_id is null))) then
    raise exception 'Alteração de checkout não permitida';
  end if;

  if (new.payment_id, new.paid_at) is distinct from (old.payment_id, old.paid_at)
     and (old.paid_at is not null or new.paid_at is null or old.delivery_fee is null
          or (old.channel = 'counter' and new.payment_id is not null)
          or (old.channel = 'online' and (old.checkout_url is null or nullif(new.payment_id, '') is null))) then
    raise exception 'Alteração de pagamento não permitida';
  end if;

  if new.collected_at is distinct from old.collected_at
     and (old.collected_at is not null or old.paid_at is null or new.phone <> ''
          or new.delivery_address <> '' or new.latitude is not null or new.longitude is not null) then
    raise exception 'Conclusão não permitida';
  end if;
  if (new.latitude is distinct from old.latitude and new.latitude is not null)
     or (new.longitude is distinct from old.longitude and new.longitude is not null)
     or (new.phone is distinct from old.phone and new.phone <> '')
     or (new.delivery_address is distinct from old.delivery_address and new.delivery_address <> '') then
    raise exception 'Alteração dos dados de entrega não permitida';
  end if;
  return new;
end
$$;
revoke all on function emilio_private.guard_order() from public, anon, authenticated;
create trigger guard_order before update on public.orders
  for each row execute function emilio_private.guard_order();

notify pgrst, 'reload schema';
