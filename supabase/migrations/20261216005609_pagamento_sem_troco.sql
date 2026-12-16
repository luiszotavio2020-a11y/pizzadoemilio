-- O valor de troco é opcional. Só se aplica a pagamentos em dinheiro.
alter table public.orders drop constraint orders_check,
  add constraint orders_change_for_check
  check (change_for is null or (method = 'cash' and change_for >= total));

alter policy check_server_key on emilio_private.server_keys using (
  digest = sha256(convert_to(
    (select current_setting('request.headers', true))::json ->> 'x-emilio-secret', 'UTF8'))
);
