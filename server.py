"""Cardápio, pedidos e confirmação de pagamentos da Pizza do Emílio."""

import argparse
import getpass
import hashlib
import hmac
import ipaddress
import json
import logging
import re
import secrets
import sys
import threading
import time
import uuid
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from http.cookies import SimpleCookie, CookieError
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request

from security import RateLimit, StaffSessions, api_open, invalid_number, unique_fields, valid_text

from config import ConfigurationError, Settings
from public_files import TYPES, read_file
from storage import StorageError, Supabase

log = logging.getLogger("pizzaria")
ROOT = Path(__file__).resolve().parent
PUBLIC = ROOT / "public"
METHODS = {"pix": "Pix", "credit": "Crédito", "debit": "Débito", "cash": "Dinheiro"}
PAYMENT_TYPES = {"pix": "bank_transfer", "credit": "credit_card", "debit": "debit_card"}
PAGBANK_TYPES = {"pix": "PIX", "credit": "CREDIT_CARD", "debit": "DEBIT_CARD"}
# Inicialização explícita impede que testes e ferramentas leiam o .env da loja.
db = TRUSTED_PROXY = None
SANDBOX = True
PRODUCTION = PAGBANK_DEBIT = False
BASE_URL = PAGBANK_TOKEN = MP_TOKEN = MP_SECRET = STAFF_USER = STAFF_TOKEN = ""
PAGBANK_API = "https://sandbox.api.pagseguro.com"
SIGNING_KEY = None


def configure(settings):
    global db, TRUSTED_PROXY, SANDBOX, PRODUCTION, BASE_URL, SIGNING_KEY
    global PAGBANK_TOKEN, PAGBANK_API, PAGBANK_DEBIT, MP_TOKEN, MP_SECRET, STAFF_USER, STAFF_TOKEN
    db = Supabase(settings)
    TRUSTED_PROXY = settings.proxy
    SANDBOX, PRODUCTION = settings.sandbox, settings.production
    BASE_URL, SIGNING_KEY = settings.base_url, settings.signing_key.encode()
    STAFF_USER, STAFF_TOKEN = settings.staff_user, settings.staff_token
    PAGBANK_TOKEN, PAGBANK_DEBIT = settings.pagbank, settings.debit
    PAGBANK_API = "https://sandbox.api.pagseguro.com" if SANDBOX else "https://api.pagseguro.com"
    MP_TOKEN, MP_SECRET = settings.mp_token, settings.mp_secret


STAFF_COOKIE = "emilio_equipe"
sessions = StaffSessions()
login_limit = RateLimit(5)
order_limit = RateLimit(30)
profile_limit = RateLimit(30)
PROFILE_COOKIE = "emilio_cliente"
PROFILE_LIFETIME = 180 * 24 * 60 * 60
HISTORY_COOKIE = "emilio_pedidos"
CURRENT_COOKIE = "emilio_atual"
PRIVACY_COOKIE = "emilio_privacidade"
PRIVACY_VERSION = "2026-12-15.2"
privacy_limit = RateLimit(30)
CHECKOUT_LOCKS = [threading.Lock() for _ in range(64)]


class Problem(Exception):
    def __init__(self, status, message, retry_after=None):
        super().__init__(message)
        self.status = status
        self.retry_after = retry_after


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def mercado_pago_enabled():
    url = urlsplit(BASE_URL)
    return bool(MP_TOKEN and MP_SECRET and url.scheme == "https" and url.hostname)


def online_methods():
    if PAGBANK_TOKEN:
        url = urlsplit(BASE_URL)
        if url.scheme != "https" or not url.hostname or len(BASE_URL + "/api/pagbank") > 100:
            raise Problem(503, "Configure o endereço HTTPS da pizzaria para receber pelo PagBank.")
        return {key: "PagBank" for key in PAGBANK_TYPES if key != "debit" or PAGBANK_DEBIT}
    if mercado_pago_enabled():
        return {key: "Mercado Pago" for key in PAYMENT_TYPES}
    return {}


def profile_key(token):
    return hashlib.sha256(token.encode()).hexdigest()


def load_profile(token):
    return db.profile(profile_key(token)) if token else None


def update_profile(token, data, expires_at):
    if "profile" not in data:
        raise Problem(400, "Informe os dados a salvar.")
    profile = data["profile"]
    if profile is None:
        if token:
            db.delete_profile(profile_key(token))
        return None, ""
    if not isinstance(profile, dict):
        raise Problem(400, "Confira seus dados.")
    name = required_text(profile.get("name"), 80, "Informe seu nome.")
    phone = phone_number(profile.get("phone", ""))
    address = profile.get("address", "")
    if not valid_text(address, 240):
        raise Problem(400, "Use até 240 caracteres para o endereço.")
    if not expires_at:
        raise Problem(403, "Ative o preenchimento automático para salvar seus dados.")
    address = address.strip()
    if not load_profile(token):
        token = secrets.token_urlsafe(32)
    db.save_profile(profile_key(token), name, address, expires_at, phone)
    return {"name": name, "address": address, "phone": phone}, token


def required_text(value, length, message):
    if not valid_text(value, length) or not value.strip():
        raise Problem(400, message)
    return value.strip()


def phone_number(value, required=False):
    if isinstance(value, str) and not value.strip() and not required:
        return ""
    if isinstance(value, str) and re.fullmatch(r"(?:\+55\s*)?[0-9 ().-]{10,22}", value.strip()):
        digits = re.sub(r"[^0-9]", "", value)
        if len(digits) in (12, 13) and digits.startswith("55"):
            digits = digits[2:]
        if re.fullmatch(r"[1-9][0-9]{9,10}", digits):
            return digits
    raise Problem(400, "Informe o telefone com DDD, com 10 ou 11 dígitos.")


def checked_fee(value):
    if type(value) is not int or not 0 <= value <= 999999:
        raise Problem(400, "Informe uma taxa de entrega válida.")
    return value


def fulfillment_input(data):
    # O cliente antigo só conhecia a retirada. A loja atual sempre envia a escolha.
    mode = data.get("fulfillment", "pickup")
    if mode not in ("pickup", "delivery"):
        raise Problem(400, "Escolha entrega ou retirada no balcão.")
    values = {"fulfillment": mode, "phone": phone_number(data.get("phone", ""), mode == "delivery"),
              "delivery_fee": 0, "delivery_address": ""}
    point = data.get("location")
    if mode == "pickup":
        if point is not None or data.get("locationConsent"):
            raise Problem(400, "A retirada no balcão não usa localização.")
        return values
    address = data.get("address", "")
    if not valid_text(address, 240) or (not address.strip() and point is None):
        raise Problem(400, "Digite o endereço de entrega ou use sua localização atual.")
    values["delivery_address"] = address.strip()
    if point is not None:
        if data.get("locationConsent") is not True or data.get("locationVersion") != PRIVACY_VERSION:
            raise Problem(400, "Autorize o envio da localização para este pedido.")
        if not isinstance(point, dict):
            raise Problem(400, "Localização inválida.")
        for key, limit in (("latitude", 90), ("longitude", 180)):
            number = point.get(key)
            if type(number) not in (float, int) or not -limit <= number <= limit:
                raise Problem(400, "Confira sua localização ou digite o endereço.")
            values[key] = round(number, 6)
        values["location_version"] = PRIVACY_VERSION
    fee = db.delivery_fee()
    if fee is not None:
        checked_fee(fee)
    if data.get("deliveryFee") != fee or type(data.get("deliveryFee")) is not type(fee):
        raise Problem(409, "A taxa de entrega mudou. Volte à sacola e confira o valor atualizado.")
    values["delivery_fee"] = fee
    return values


def order_input(data):
    request_id = data.get("requestId")
    try:
        request_id = str(uuid.UUID(request_id))
    except (ValueError, TypeError, AttributeError):
        raise Problem(400, "Atualize a sacola e tente novamente.")
    name = required_text(data.get("name"), 80, "Informe seu nome (até 80 caracteres).")
    method = data.get("method")
    if not isinstance(method, str) or method not in METHODS:
        raise Problem(400, "Escolha uma forma de pagamento.")
    cart = data.get("items")
    if not isinstance(cart, list) or not 1 <= len(cart) <= 99:
        raise Problem(400, "Adicione de 1 a 99 itens ao pedido.")
    catalog = {item["id"]: item for item in json.loads(read_file(PUBLIC, "menu.json"))}
    lines = []
    for item in cart:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str) or item["id"] not in catalog:
            raise Problem(400, "Um dos itens está indisponível. Revise a sacola.")
        product = catalog[item["id"]]
        quantity = item.get("quantity")
        if type(quantity) is not int or not 1 <= quantity <= 99:
            raise Problem(400, "Escolha uma quantidade entre 1 e 99.")
        note = item.get("note", "")
        if not valid_text(note, 250):
            raise Problem(400, "Use até 250 caracteres na observação.")
        separator = " " if product["category"] == "Bebidas" else " · "
        lines.append({
            "id": product["id"], "name": product["name"] + separator + product["variant"],
            "price": product["price"],
            "quantity": quantity, "note": note.strip(),
        })
    if sum(item["quantity"] for item in lines) > 99:
        raise Problem(400, "O limite é de 99 itens por pedido.")
    subtotal = sum(item["price"] * item["quantity"] for item in lines)
    if subtotal < 2000:
        raise Problem(400, "O pedido mínimo é de R$ 20,00 em produtos.")
    if type(data.get("subtotal", subtotal)) is not int or data.get("subtotal", subtotal) != subtotal:
        raise Problem(409, "Os preços mudaram. Atualize a página e confira sua sacola.")
    fulfillment = fulfillment_input(data)
    total = subtotal + (fulfillment["delivery_fee"] or 0)
    change_for = data.get("changeFor")
    if change_for is not None and (
        method != "cash" or fulfillment["delivery_fee"] is None
        or type(change_for) is not int or not total <= change_for <= 99_999_999
    ):
        raise Problem(400, "O valor para troco precisa cobrir o total do pedido.")
    details = (name, method, lines, change_for, fulfillment)
    fingerprint = hmac.digest(SIGNING_KEY, b"order:" + request_id.encode() +
                              json.dumps(details, sort_keys=True).encode(), "sha256").hex()
    if "latitude" in fulfillment:
        fulfillment["location_consent_at"] = now()
    return request_id, name, method, lines, total, change_for, fingerprint, fulfillment


def order_summary(row):
    return {
        "orderId": row["id"], "number": f'{row["number"]:04d}', "total": row["total"],
        "status": "paid" if row["paid_at"] else "pending", "createdAt": row["created_at"],
        "collectedAt": row["collected_at"],
        "fulfillment": row.get("fulfillment", "pickup"), "deliveryFee": row.get("delivery_fee", 0),
    }


def public_order(row):
    return {
        **order_summary(row), "name": row["name"],
        "method": row["method"], "channel": row["channel"],
        "provider": row["provider"], "sandbox": SANDBOX,
        "items": row["items"], "changeFor": row["change_for"],
        "checkoutUrl": None if row["paid_at"] else row["checkout_url"],
        "hasLocation": row.get("latitude") is not None,
    }


def staff_order(row):
    order = public_order(row)
    order.pop("checkoutUrl")
    if not row["collected_at"]:
        order.update(phone=row.get("phone", ""), address=row.get("delivery_address", ""))
        if order["hasLocation"] and row["paid_at"]:
            order["location"] = {"latitude": row["latitude"], "longitude": row["longitude"]}
    return order


def billable_items(row):
    items = list(row["items"])
    if row.get("delivery_fee"):
        items.append({"id": "entrega", "name": "Taxa de entrega", "quantity": 1, "price": row["delivery_fee"]})
    return items


def valid_id(value):
    return isinstance(value, str) and re.fullmatch(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", value)


def find_order(order_id):
    try:
        order_id = str(uuid.UUID(order_id))
    except (ValueError, TypeError, AttributeError):
        raise Problem(404, "Pedido não encontrado.")
    order = db.order("id", order_id)
    if not order:
        raise Problem(404, "Pedido não encontrado.")
    return order


def payment_request(url, token, body=None, request_id=None):
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    if request_id:
        headers["X-Idempotency-Key"] = request_id
    request = Request(url, data=json.dumps(body).encode() if body is not None else None, headers=headers)
    try:
        with api_open(request, timeout=12) as response:
            result = json.load(response)
            if not isinstance(result, dict):
                raise ValueError()
            return result
    except (HTTPError, URLError, TimeoutError, ValueError):
        raise Problem(502, "O serviço de pagamento está indisponível. Tente novamente.")


def checkout_host(url):
    if not isinstance(url, str) or not url.isascii() or "\\" in url or any(c.isspace() for c in url):
        return ""
    try:
        target = urlsplit(url)
        if (target.scheme == "https" and target.hostname and target.username is None
                and target.port in (None, 443) and re.fullmatch(r"[a-z0-9.-]+", target.hostname)):
            return target.hostname
    except ValueError:
        pass
    return ""


def pagbank_checkout(row):
    order_id = row["id"]
    callback = BASE_URL + "/api/payments/return"
    body = {
        "reference_id": order_id,
        "items": [{
            "reference_id": line["id"], "name": line["name"],
            "quantity": line["quantity"], "unit_amount": line["price"],
        } for line in billable_items(row)],
        "payment_methods": [{"type": PAGBANK_TYPES[row["method"]]}],
        "redirect_url": callback,
        "return_url": callback,
        "payment_notification_urls": [BASE_URL + "/api/pagbank"],
    }
    if row["method"] == "credit":
        body["payment_methods_configs"] = [{
            "type": "CREDIT_CARD",
            "config_options": [{"option": "INSTALLMENTS_LIMIT", "value": "1"}],
        }]
    result = payment_request(PAGBANK_API + "/checkouts", PAGBANK_TOKEN, body, order_id)
    url = next((entry.get("href") for entry in result.get("links", []) if entry.get("rel") == "PAY"), "")
    host = checkout_host(url)
    checkout_id = result.get("id", "")
    if (not host.endswith((".pagbank.com.br", ".pagseguro.uol.com.br", ".pagseguro.com.br"))
        or (not SANDBOX and "sandbox" in host.split("."))
        or not re.fullmatch(r"CHEC_[a-zA-Z0-9-]{1,80}", checkout_id)
        or result.get("reference_id", order_id) != order_id):
        raise Problem(502, "O PagBank não conseguiu abrir o pagamento. Tente novamente.")
    return url, checkout_id


def verify_pagbank(body):
    # A notificação identifica o pedido. O pagamento é consultado com a conta da loja.
    resource = body.get("id")
    if not isinstance(resource, str) or not re.fullmatch(r"ORDE_[a-zA-Z0-9-]{1,80}", resource):
        return
    result = payment_request(PAGBANK_API + "/orders/" + resource, PAGBANK_TOKEN)
    reference = result.get("reference_id")
    if result.get("id") != resource or not valid_id(reference) or reference != body.get("reference_id"):
        return
    row = db.order("id", reference)
    if (not row or row["id"] != reference or row["provider"] != "PagBank"
            or row["channel"] != "online" or row["paid_at"] or not row.get("checkout_id")
            or row["sandbox"] is not SANDBOX
            or result.get("checkout_id", row["checkout_id"]) != row["checkout_id"]):
        return
    for charge in result.get("charges", []):
        amount = charge.get("amount", {})
        summary = amount.get("summary", {})
        identifier = charge.get("id", "")
        if (charge.get("status") != "PAID" or not re.fullmatch(r"CHAR_[a-zA-Z0-9-]{1,80}", identifier)
            or charge.get("payment_method", {}).get("type") != PAGBANK_TYPES[row["method"]]
            or amount.get("currency") != "BRL" or type(amount.get("value")) is not int
            or amount["value"] != row["total"]
            or summary.get("paid", amount["value"]) != row["total"] or summary.get("refunded", 0) != 0):
            continue
        db.update_order(reference, {"payment_id": identifier, "paid_at": now()},
                        {"paid_at": "is.null", "channel": "eq.online", "provider": "eq.PagBank",
                         "checkout_id": "eq." + row["checkout_id"], "total": "eq." + str(row["total"])})
        return


def create_preference(row):
    order_id = row["id"]
    callback = BASE_URL + "/api/payments/return"
    chosen_type = PAYMENT_TYPES[row["method"]]
    excluded = ["credit_card", "debit_card", "bank_transfer", "ticket", "atm",
                "prepaid_card", "digital_wallet"]
    payment_methods = {"excluded_payment_types": [{"id": t} for t in excluded if t != chosen_type]}
    if row["method"] == "pix":
        payment_methods["default_payment_method_id"] = "pix"
    preference = {
        "external_reference": order_id,
        "items": [{
            "id": line["id"], "title": line["name"], "quantity": line["quantity"],
            "currency_id": "BRL", "unit_price": line["price"] / 100,
        } for line in billable_items(row)],
        "payment_methods": payment_methods,
        "back_urls": {state: callback for state in ("success", "failure", "pending")},
        "auto_return": "approved",
        "notification_url": BASE_URL + "/api/payments/webhook?source_news=webhooks",
    }
    response = payment_request("https://api.mercadopago.com/checkout/preferences", MP_TOKEN, preference, order_id)
    url = response.get("sandbox_init_point" if SANDBOX else "init_point", "")
    hostname = checkout_host(url)
    valid_host = hostname == "mercadopago.com.br" or hostname.endswith(".mercadopago.com.br")
    if (not valid_host or not re.fullmatch(r"[0-9]{1,30}", str(response.get("collector_id")))
            or response.get("external_reference", order_id) != order_id
            or (not SANDBOX and "sandbox" in hostname.split("."))):
        raise Problem(502, "A operadora não conseguiu abrir o pagamento. Tente novamente.")
    return url, str(response["collector_id"])


def create_order(data):
    request_id, name, method, items, total, change_for, fingerprint, fulfillment = order_input(data)
    provider = online_methods().get(method) if fulfillment["delivery_fee"] is not None else None
    channel = "online" if provider else "counter"
    if data.get("channel", channel) != channel:
        raise Problem(409, "As formas de pagamento mudaram. Atualize o cardápio e tente de novo.")
    row = db.create_order({
        "id": str(uuid.uuid4()), "request_id": request_id, "fingerprint": fingerprint,
        "name": name, "method": method, "channel": channel, "provider": provider,
        "items": items, "total": total, "change_for": change_for,
        **fulfillment,
    })
    if not row or row["fingerprint"] != fingerprint:
        raise Problem(409, "A sacola mudou. Inicie um novo pedido.")
    if row["channel"] == "counter" or row["checkout_url"] or row["paid_at"]:
        return public_order(row)

    lock = CHECKOUT_LOCKS[int(request_id[-2:], 16) % len(CHECKOUT_LOCKS)]
    with lock:
        row = find_order(row["id"])
        if row["checkout_url"] or row["paid_at"]:
            return public_order(row)
        if row["provider"] != provider:
            raise Problem(409, "A operadora mudou. Atualize o cardápio e refaça o pedido.")
        if provider == "PagBank":
            url, checkout_id = pagbank_checkout(row)
            payment = {"checkout_url": url, "checkout_id": checkout_id}
        else:
            url, collector_id = create_preference(row)
            payment = {"checkout_url": url, "collector_id": collector_id}
        updated = db.update_order(row["id"], payment, {"checkout_url": "is.null", "paid_at": "is.null"})
        return public_order(updated)


def verify_payment(payment_id, expected_order=None):
    """Somente o comprovante obtido da conta da pizzaria pode liberar um pagamento online."""
    if not mercado_pago_enabled() or not re.fullmatch(r"[0-9]{1,30}", str(payment_id)):
        return
    result = payment_request("https://api.mercadopago.com/v1/payments/" + str(payment_id), MP_TOKEN)
    order_id = result.get("external_reference")
    if (not valid_id(order_id) or (expected_order and order_id != expected_order)
        or result.get("live_mode") is not PRODUCTION
        or str(result.get("id")) != str(payment_id) or result.get("status") != "approved"
        or result.get("currency_id") != "BRL"):
        return
    try:
        received = Decimal(str(result["transaction_amount"])) * 100
        refunded = Decimal(str(result.get("transaction_amount_refunded", 0)))
    except (KeyError, TypeError, InvalidOperation):
        return
    row = db.order("id", order_id)
    if (row is None or row["id"] != order_id or row["sandbox"] is not SANDBOX
        or not row["collector_id"] or row["paid_at"] or row["channel"] != "online" or row["provider"] != "Mercado Pago"
        or received != row["total"] or refunded != 0
        or str(result.get("collector_id")) != row["collector_id"]
        or result.get("payment_type_id") != PAYMENT_TYPES.get(row["method"])
        or (row["method"] == "pix" and result.get("payment_method_id") != "pix")):
        return
    db.update_order(order_id, {"payment_id": str(payment_id), "paid_at": now()},
                    {"paid_at": "is.null", "channel": "eq.online", "provider": "eq.Mercado Pago",
                     "collector_id": "eq." + row["collector_id"], "total": "eq." + str(row["total"])})


def verify_notification(headers, query):
    if not mercado_pago_enabled():
        raise Problem(503, "Pagamento online indisponível.")
    signatures = headers.get_all("x-signature", [])
    request_ids = headers.get_all("x-request-id", [])
    ids = query.get("data.id", [])
    if len(signatures) != 1 or len(request_ids) > 1 or len(ids) != 1:
        raise Problem(401, "Notificação inválida.")
    fields = {}
    for part in signatures[0].split(","):
        key, sep, value = part.strip().partition("=")
        key = key.lower()
        if not sep or key in fields:
            raise Problem(401, "Notificação inválida.")
        fields[key] = value
    payment_id = ids[0]
    timestamp = fields.get("ts", "")
    if (not re.fullmatch(r"[0-9]{1,30}", payment_id) or not re.fullmatch(r"[0-9]{10}(?:[0-9]{3})?", timestamp)
            or abs(int(timestamp[:10]) - time.time()) > 300
            or (request_ids and not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", request_ids[0]))):
        raise Problem(401, "Notificação inválida.")
    # Conforme o SDK oficial, só incluir request-id se o cabeçalho estiver presente.
    request = f"request-id:{request_ids[0]};" if request_ids else ""
    manifest = f"id:{payment_id};{request}ts:{timestamp};"
    signature = hmac.digest(MP_SECRET.encode(), manifest.encode(), "sha256").hex()
    if not hmac.compare_digest(signature.encode(), fields.get("v1", "").encode()):
        raise Problem(401, "Notificação inválida.")
    return payment_id


def quote_delivery(row, fee):
    if row.get("fulfillment") != "delivery" or row["delivery_fee"] is not None or row["paid_at"]:
        raise Problem(409, "A taxa deste pedido já foi definida ou não se aplica.")
    total = sum(line["price"] * line["quantity"] for line in row["items"]) + checked_fee(fee)
    updated = db.update_order(row["id"], {"delivery_fee": fee, "total": total},
                              {"delivery_fee": "is.null", "paid_at": "is.null", "fulfillment": "eq.delivery"})
    if not updated or updated["delivery_fee"] != fee:
        raise Problem(409, "Outro atendente atualizou este pedido. Atualize a fila.")
    return staff_order(updated)


def confirm_counter(row):
    if row.get("delivery_fee", 0) is None:
        raise Problem(409, "Defina a taxa combinada com o cliente antes de confirmar o pagamento.")
    if row["channel"] != "counter":
        raise Problem(409, "O pagamento online exige confirmação da operadora.")
    updated = db.update_order(row["id"], {"paid_at": now()},
                              {"paid_at": "is.null", "channel": "eq.counter"})
    return public_order(updated)


def collect_order(row):
    if not row["paid_at"]:
        raise Problem(409, "Confirme o pagamento antes de concluir o pedido.")
    updated = db.update_order(row["id"], {"collected_at": now(), "latitude": None, "longitude": None,
                                         "phone": "", "delivery_address": ""},
                              {"paid_at": "not.is.null", "collected_at": "is.null"})
    return public_order(updated)


def staff_list(kitchen, include_online=False):
    return [staff_order(row) for row in db.queue(kitchen, include_online)]


class Server(ThreadingHTTPServer):
    def handle_error(self, request, client_address):
        log.warning("conexao_interrompida")


class Handler(BaseHTTPRequestHandler):
    timeout = 15

    def version_string(self):
        return "Cardapio"

    def log_message(self, *args):
        # BaseHTTPRequestHandler inclui URL e cabeçalhos inválidos em alguns erros.
        pass

    def log_request(self, code="-", size="-"):
        if isinstance(code, int) and code >= 400:
            log.info("http_resposta status=%d", code)

    def send_error(self, code, message=None, explain=None):
        self.close_connection = True
        self.send_response(code)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def trusted_proxy(self):
        return TRUSTED_PROXY and ipaddress.ip_address(self.client_address[0]) in TRUSTED_PROXY

    def https(self):
        return bool(self.trusted_proxy() and self.headers.get_all("X-Forwarded-Proto") == ["https"]
                    and self.headers.get_all("Host") == [urlsplit(BASE_URL).netloc]
                    and BASE_URL.startswith("https://"))

    def parse_request(self):
        if not super().parse_request():
            return False
        target = self.requestline.split()[1]
        if not target.startswith("/") or target.startswith("//") or "#" in target:
            self.send_error(400)
            return False
        if PRODUCTION and not self.https():
            self.send_error(403)
            return False
        return True

    def end_headers(self):
        self.send_header("Content-Security-Policy", (
            "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self'; "
            "font-src 'self'; connect-src 'self'; object-src 'none'; frame-ancestors 'none'; "
            "base-uri 'none'; form-action 'none'"
        ))
        self.send_header("X-Frame-Options", "DENY")
        page = getattr(self, "path", "").split("?", 1)[0]
        geo = "(self)" if page in ("/", "/index.html") else "()"
        self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=" + geo)
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        if PRODUCTION and hasattr(self, "headers") and self.https():
            self.send_header("Strict-Transport-Security", "max-age=31536000")
        if page.startswith(("/api/", "/equipe")):
            self.send_header("Cache-Control", "no-store")
        else:
            self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def json_response(self, status, data, cookie=None, retry_after=None):
        raw = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        for value in cookie if isinstance(cookie, list) else [cookie]:
            if value is not None:
                self.send_header("Set-Cookie", value)
        if retry_after:
            self.send_header("Retry-After", str(retry_after))
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def input(self, pagbank=False, limit=100_000):
        if len(self.headers.get_all("Content-Type", [])) != 1 or self.headers.get_content_type() != "application/json":
            raise Problem(415, "Envie os dados em JSON.")
        try:
            lengths = self.headers.get_all("Content-Length", [])
            if "Transfer-Encoding" in self.headers or len(lengths) != 1 or not lengths[0].isdigit():
                raise Problem(400, "Tamanho da solicitação inválido.")
            length = int(lengths[0])
            if length > limit:
                raise Problem(413, "Dados acima do tamanho permitido.")
            raw = self.rfile.read(length)
            if not raw or len(raw) != length:
                raise Problem(400, "Dados do pedido inválidos.")
            if pagbank:
                signature = hashlib.sha256(PAGBANK_TOKEN.encode() + b"-" + raw).hexdigest()
                signatures = self.headers.get_all("x-authenticity-token", [])
                if (not PAGBANK_TOKEN or len(signatures) != 1
                        or not hmac.compare_digest(signature.encode(), signatures[0].encode())):
                    raise Problem(401, "Notificação inválida.")
            data = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_fields, parse_constant=invalid_number)
        except (ValueError, RecursionError):
            raise Problem(400, "Dados do pedido inválidos.")
        if not isinstance(data, dict):
            raise Problem(400, "Dados do pedido inválidos.")
        return data

    def cookie(self, name):
        cookies = SimpleCookie()
        try:
            cookies.load(self.headers.get("Cookie", ""))
        except CookieError:
            return ""
        return cookies[name].value if name in cookies else ""

    def check_origin(self):
        site = self.headers.get("Sec-Fetch-Site")
        origins = self.headers.get_all("Origin", [])
        scheme = "https" if self.https() else "http"
        expected = BASE_URL or f"{scheme}://{self.headers.get('Host', '')}"
        machine = self.path.startswith("/api/staff/") and self.headers.get("Authorization", "").startswith("Bearer ")
        if ((PRODUCTION and self.command == "POST" and not origins and not machine)
                or (site and self.headers.get_all("Sec-Fetch-Site") != ["same-origin"]) or len(origins) > 1
                or (origins and origins[0].lower() != expected.lower())):
            raise Problem(403, "Origem da solicitação não permitida.")

    def rate_limit(self, limiter, *, success=False):
        source = self.client_address[0]
        real = self.headers.get_all("X-Real-IP", [])
        if self.trusted_proxy() and len(real) == 1:
            try:
                source = str(ipaddress.ip_address(real[0]))
            except ValueError:
                pass
        wait = limiter.check(source, success=success)
        if wait:
            raise Problem(429, f"Muitas tentativas. Tente de novo em {wait} s.", wait)

    def staff_cookie(self, token):
        cookie = f"{STAFF_COOKIE}={token}; Path=/api/staff; HttpOnly; SameSite=Strict"
        if not token:
            cookie += "; Max-Age=0"
        return cookie + ("; Secure" if self.https() else "")

    def login(self):
        data = self.input(limit=4096)
        username, password = data.get("username"), data.get("password")
        valid = False
        if STAFF_TOKEN and isinstance(username, str) and isinstance(password, str):
            try:
                user_ok = secrets.compare_digest(username.encode(), STAFF_USER.encode())
                password_ok = secrets.compare_digest(password.encode(), STAFF_TOKEN.encode())
                valid = user_ok and password_ok
            except UnicodeEncodeError:
                pass
        self.rate_limit(login_limit, success=valid)
        if not valid:
            raise Problem(401, "Confira o usuário e a senha.")
        token, csrf = sessions.start(self.cookie(STAFF_COOKIE))
        return self.json_response(200, {"csrf": csrf}, self.staff_cookie(token))

    def require_staff(self, *, logout=False):
        if any(len(self.headers.get_all(name, [])) > 1 for name in ("Authorization", "X-CSRF-Token", "Cookie")):
            raise Problem(401, "Acesso exclusivo da equipe.")
        supplied = self.headers.get("Authorization", "")
        if supplied and not logout:
            # Integrações de servidor continuam usando Bearer. O painel usa uma sessão.
            valid = bool(STAFF_TOKEN) and secrets.compare_digest(
                supplied.encode(), b"Bearer " + STAFF_TOKEN.encode()
            )
            self.rate_limit(login_limit, success=valid)
            if valid:
                return
        elif STAFF_TOKEN and sessions.authorize(
            self.cookie(STAFF_COOKIE), self.headers.get("X-CSRF-Token", ""),
            poll=self.command == "GET" and self.headers.get("X-Emilio-Poll") == "1",
            logout=logout,
        ):
            return
        raise Problem(401, "Acesso exclusivo da equipe.")

    def client_cookie(self, name, value, path, max_age=None):
        cookie = f"{name}={value}; Path={path}; HttpOnly; SameSite=Lax"
        if max_age is not None:
            cookie += f"; Max-Age={max_age}"
        return cookie + ("; Secure" if self.https() else "")

    def privacy_choice(self):
        token = self.cookie(PRIVACY_COOKIE)
        if re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
            row = db.privacy_choice(profile_key(token))
            if row and row["version"] == PRIVACY_VERSION:
                return row
        return {}

    @staticmethod
    def remaining(choice):
        expiry = datetime.fromisoformat(choice["expires_at"].replace("Z", "+00:00"))
        return max(0, int((expiry - datetime.now(timezone.utc)).total_seconds()))

    def privacy(self, method):
        cookies = []
        choice = self.privacy_choice()
        if method == "POST":
            self.rate_limit(privacy_limit)
            data = self.input(limit=1024)
            source = data.get("source")
            if data.get("version") != PRIVACY_VERSION:
                raise Problem(409, "As políticas mudaram. Atualize a página e revise suas escolhas.")
            if (source not in ("notice", "settings", "profile", "checkout")
                    or type(data.get("profile")) is not bool or type(data.get("history")) is not bool):
                raise Problem(400, "Revise suas preferências de cookies.")
            if source in ("profile", "checkout"):
                # O formulário de dados só permite habilitar o preenchimento automático.
                if not data["profile"]:
                    raise Problem(400, "Confirme a opção de salvar os dados.")
                data["history"] = choice.get("history", False)
            token = self.cookie(PRIVACY_COOKIE) if choice else secrets.token_urlsafe(32)
            choice = db.record_choice(profile_key(token), PRIVACY_VERSION, source,
                                      data["profile"], data["history"])
            cookies.append(self.client_cookie(PRIVACY_COOKIE, token, "/api", PROFILE_LIFETIME))
            if not choice["profile"]:
                previous = self.cookie(PROFILE_COOKIE)
                if previous:
                    db.delete_profile(profile_key(previous))
                cookies.append(self.client_cookie(PROFILE_COOKIE, "", "/api/profile", 0))
            if not choice["history"]:
                cookies.append(self.client_cookie(HISTORY_COOKIE, "", "/api/orders", 0))
        return self.json_response(200, {
            "version": PRIVACY_VERSION, "decided": bool(choice),
            "profile": choice.get("profile", False), "history": choice.get("history", False),
            "savedAt": choice.get("created_at"), "expiresAt": choice.get("expires_at"),
        }, cookies)

    def profile(self, method):
        token = self.cookie(PROFILE_COOKIE)
        if method == "GET":
            enabled = token and self.privacy_choice().get("profile")
            return self.json_response(200, {"profile": load_profile(token) if enabled else None})
        self.rate_limit(profile_limit)
        data = self.input(limit=4096)
        choice = self.privacy_choice() if data.get("profile") is not None else {}
        expiry = choice.get("expires_at") if choice.get("profile") else None
        profile, token = update_profile(token, data, expiry)
        cookie = self.client_cookie(PROFILE_COOKIE, token, "/api/profile", self.remaining(choice) if profile else 0)
        return self.json_response(200, {"profile": profile}, cookie)

    def sign_receipt(self, purpose, value):
        # Uma autorização de histórico pertence ao navegador que autorizou o armazenamento.
        browser = self.cookie(PRIVACY_COOKIE) if purpose == HISTORY_COOKIE else ""
        message = f"{SANDBOX}:{purpose}:{browser}:{value}".encode()
        return hmac.digest(SIGNING_KEY, message, "sha256").hex()

    def signed_ids(self, purpose, ids, lifetime):
        expiry = int(time.time()) + lifetime
        value = ".".join([str(expiry), *(uuid.UUID(oid).hex for oid in ids)])
        return value + "." + self.sign_receipt(purpose, value)

    def read_ids(self, purpose):
        value, _, signature = self.cookie(purpose).rpartition(".")
        if (not re.fullmatch(r"[0-9a-f]{64}", signature) or len(value) > 1700
                or not hmac.compare_digest(signature, self.sign_receipt(purpose, value))):
            return []
        expiry, *ids = value.split(".")
        if int(expiry) <= time.time():
            return []
        return [str(uuid.UUID(oid)) for oid in ids]

    def authorized_ids(self, choice=None):
        ids = self.read_ids(CURRENT_COOKIE)
        if self.cookie(HISTORY_COOKIE):
            if choice is None:
                choice = self.privacy_choice()
            if choice.get("history"):
                ids.extend(self.read_ids(HISTORY_COOKIE))
        return list(dict.fromkeys(ids))[:50]

    def history_cookie(self, ids, choice):
        recent = list(dict.fromkeys(ids + self.read_ids(HISTORY_COOKIE)))[:50]
        lifetime = self.remaining(choice)
        value = self.signed_ids(HISTORY_COOKIE, recent, lifetime)
        return self.client_cookie(HISTORY_COOKIE, value, "/api/orders", lifetime)

    def history(self, method):
        choice = self.privacy_choice()
        if method == "GET":
            ids = self.authorized_ids(choice)
            rows = db.history(ids) if ids else []
            return self.json_response(200, {"orders": [order_summary(row) for row in rows if row["id"] in ids]})
        if not choice.get("history"):
            raise Problem(403, "Ative o histórico para lembrar pedidos neste navegador.")
        ids = self.input(limit=4096).get("ids")
        if not isinstance(ids, list) or not 1 <= len(ids) <= 50 or not all(
            isinstance(value, str) and valid_id(value) for value in ids
        ):
            raise Problem(400, "Histórico inválido.")
        if not set(ids).issubset(self.authorized_ids(choice)):
            raise Problem(403, "Abra os pedidos no navegador em que foram feitos.")
        return self.json_response(200, {"ok": True}, self.history_cookie(ids, choice))

    def route(self, method):
        parts = urlsplit(self.path)
        path = parts.path.rstrip("/")
        try:
            query = parse_qs(parts.query, keep_blank_values=True, max_num_fields=64)
        except ValueError:
            raise Problem(400, "Solicitação inválida.")
        # A operadora chama os webhooks com assinatura. O retorno é uma navegação externa.
        if path not in ("/api/pagbank", "/api/payments/webhook", "/api/payments/return"):
            self.check_origin()
        if path == "/api/profile/privacy":
            return self.privacy(method)
        if path == "/api/profile":
            return self.profile(method)
        if method == "GET" and path == "/api/config":
            methods = online_methods()
            return self.json_response(200, {
                "onlinePayments": bool(methods), "onlineMethods": methods, "sandbox": SANDBOX,
                "deliveryFee": db.delivery_fee(),
            })
        if method == "POST" and path == "/api/pagbank":
            verify_pagbank(self.input(pagbank=True))
            return self.json_response(200, {"received": True})
        if method == "POST" and path == "/api/orders":
            self.rate_limit(order_limit)
            data = self.input()
            choice = self.privacy_choice()
            order = create_order(data)
            # O recibo atual continua acessível durante a sessão mesmo sem histórico.
            current = self.signed_ids(CURRENT_COOKIE, [order["orderId"]], 86400)
            cookies = [self.client_cookie(CURRENT_COOKIE, current, "/api")]
            if choice.get("history"):
                cookies.append(self.history_cookie([order["orderId"]], choice))
            return self.json_response(201, order, cookies)
        if path == "/api/orders/history":
            return self.history(method)
        revoke = re.fullmatch(r"/api/orders/([0-9a-f-]{36})/remove-location", path)
        if method == "POST" and (revoke or path == "/api/orders/remove-location"):
            body = self.input(limit=256)
            oid = revoke[1] if revoke else body.get("orderId")
            if not valid_id(oid) or oid not in self.authorized_ids():
                raise Problem(403, "Abra o pedido no navegador em que foi feito.")
            row = find_order(oid)
            if row.get("latitude") is not None:
                row = db.update_order(row["id"], {"latitude": None, "longitude": None},
                                      {"fulfillment": "eq.delivery"})
            return self.json_response(200, public_order(row))
        if method == "GET" and re.fullmatch(r"/api/orders/(?:[0-9a-f-]{36}|receipt|atual)", path):
            oid = path.rsplit("/", 1)[1]
            if oid == "receipt":
                oid = self.headers.get("X-Order-Id", "")
            if oid == "atual":
                ids = self.read_ids(CURRENT_COOKIE)
                oid = ids[0] if ids else None
            if not oid or oid not in self.authorized_ids():
                raise Problem(404, "Pedido indisponível. Abra no navegador em que fez a compra.")
            return self.json_response(200, public_order(find_order(oid)))
        if method == "POST" and path == "/api/payments/webhook":
            payment_id = verify_notification(self.headers, query)
            body = self.input()
            resource = body.get("data")
            if body.get("type") == "payment" and isinstance(resource, dict) and str(resource.get("id")) == payment_id:
                verify_payment(payment_id)
            return self.json_response(200, {"received": True})
        if method == "GET" and path == "/api/payments/return":
            current = self.read_ids(CURRENT_COOKIE)
            if current and query.get("payment_id") and query.get("order", current) == current:
                try:
                    verify_payment(query["payment_id"][0], expected_order=current[0])
                except Problem as error:
                    if error.status != 502:
                        raise
                    # O webhook continua responsável pela conciliação se a operadora estiver indisponível.
            self.send_response(303)
            self.send_header("Location", "/#pedido=atual")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if path.startswith("/api/staff/"):
            if method == "POST" and path == "/api/staff/login":
                return self.login()
            if method == "POST" and path == "/api/staff/logout":
                self.require_staff(logout=True)
                return self.json_response(200, {"ok": True}, self.staff_cookie(""))
            self.require_staff()
            if method == "POST" and path == "/api/staff/delivery-fee":
                data = self.input(limit=256)
                if "fee" not in data:
                    raise Problem(400, "Informe como cobrar a entrega.")
                fee = None if data["fee"] is None else checked_fee(data["fee"])
                db.set_delivery_fee(fee)
                return self.json_response(200, {"deliveryFee": fee})
            quote = re.fullmatch(r"/api/staff/orders/([0-9a-f-]{36})/fee", path)
            if method == "POST" and quote:
                fee = checked_fee(self.input(limit=256).get("fee"))
                return self.json_response(200, quote_delivery(find_order(quote[1]), fee))
            if method == "GET" and path in ("/api/staff/pending", "/api/staff/kitchen"):
                return self.json_response(200, {
                    "orders": staff_list(path.endswith("kitchen"), include_online=True),
                    "sandbox": SANDBOX,
                })
            action = re.fullmatch(r"/api/staff/orders/([0-9a-f-]{36})/(confirm|collect)", path)
            if method == "POST" and action:
                row = find_order(action[1])
                order = confirm_counter(row) if action[2] == "confirm" else collect_order(row)
                return self.json_response(200, order)
        raise Problem(404, "Caminho não encontrado.")

    def handle_api(self, method):
        try:
            self.route(method)
        except Problem as error:
            if error.status >= 500:
                log.warning("falha_servico status=%d", error.status)
            self.json_response(error.status, {"error": str(error)}, retry_after=error.retry_after)
        except StorageError:
            log.warning("armazenamento_indisponivel")
            self.json_response(503, {"error": "Serviço temporariamente indisponível. Tente de novo."})
        except Exception:
            log.error("falha_interna_api")
            self.json_response(500, {"error": "Não foi possível concluir agora. Tente novamente."})

    def do_HEAD(self):
        self.serve_file()

    def serve_file(self):
        path = self.path.partition("?")[0]
        name = "index.html" if path == "/" else path[1:]
        try:
            content = read_file(PUBLIC, name)
        except OSError:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", TYPES[name.rsplit(".", 1)[1]])
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        if self.command == "GET":
            self.wfile.write(content)

    def do_GET(self):
        if self.path.startswith("/api/"):
            self.handle_api("GET")
        else:
            self.serve_file()

    def do_POST(self):
        self.handle_api("POST")


def money(cents):
    return "R$ " + f"{cents / 100:.2f}".replace(".", ",")


def show_order(order):
    if not sys.stdout.isatty():
        print("Detalhes disponíveis somente no terminal interativo da equipe.")
        return
    print(f"#{order['number']} · {order['name']} · {METHODS[order['method']]} · {money(order['total'])}")
    if order.get("fulfillment") == "delivery":
        fee = order["deliveryFee"]
        print("  Entrega · " + ("taxa a confirmar" if fee is None else money(fee)))
        print("  " + order.get("phone", "") + " · " + order.get("address", ""))
    for item in order["items"]:
        note = f" ({item['note']})" if item["note"] else ""
        print(f"  {item['quantity']} × {item['name']}{note}")
    if order["changeFor"] is not None:
        print(f"  Troco para {money(order['changeFor'])}")


def clean_expired_data():
    while True:
        try:
            db.clear_expired_profiles()
        except Exception:
            log.warning("limpeza_adiada")
        threading.Event().wait(3600)


def main():
    settings = Settings.load()
    configure(settings)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", nargs="?", choices=("servir", "pendentes", "confirmar", "cozinha"), default="servir")
    parser.add_argument("number", type=int, nargs="?", help="número do pedido recebido no caixa")
    parser.add_argument("--port", type=int, default=settings.port)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.exit(1, "Porta inválida.\n")
    if args.action == "servir":
        threading.Thread(target=clean_expired_data, daemon=True).start()
        server = Server((settings.host, args.port), Handler)
        print(f"Cardápio disponível na porta {server.server_port}.", flush=True)
        server.serve_forever()
    if args.action != "servir" and PRODUCTION:
        if not STAFF_TOKEN or not sys.stdin.isatty() or not sys.stdout.isatty():
            parser.exit(1, "Use o terminal autorizado da equipe.\n")
        if not secrets.compare_digest(getpass.getpass("Senha da equipe: ").encode(), STAFF_TOKEN.encode()):
            parser.exit(1, "Acesso exclusivo da equipe.\n")
    if args.action == "confirmar":
        row = db.order("number", args.number) if args.number else None
        if not row:
            parser.exit(1, "Pedido não encontrado.\n")
        try:
            order = confirm_counter(row)
        except Problem as error:
            parser.exit(1, str(error) + "\n")
        print("Pagamento confirmado. Pedido liberado para a cozinha.")
        show_order(order)
    elif args.action in ("pendentes", "cozinha"):
        orders = staff_list(args.action == "cozinha")
        if not orders:
            print("Nenhum pedido.")
        for order in orders:
            show_order(order)


if __name__ == "__main__":
    try:
        logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
        main()
    except ConfigurationError as error:
        sys.exit(str(error))
    except Exception:
        sys.exit("Não foi possível concluir a operação. Verifique o serviço e as configurações.")
