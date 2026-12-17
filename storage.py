"""Acesso à Data API do Supabase, exclusivo do servidor do cardápio."""

import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request

from security import api_open


class StorageError(Exception):
    pass


def load_environment():
    path = Path(__file__).with_name(".env")
    if path.is_file():
        for line in path.read_text().splitlines():
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            name, separator, value = line.partition("=")
            if separator and name.strip().isidentifier():
                os.environ.setdefault(name.strip(), value.strip())


class Supabase:
    def __init__(self, sandbox):
        self.sandbox = sandbox
        url = os.getenv("SUPABASE_URL", "").rstrip("/")
        key = os.getenv("SUPABASE_PUBLISHABLE_KEY")
        secret = os.getenv("PIZZA_DB_SECRET")
        if not url.startswith("https://") or not key or not secret:
            raise StorageError("Configure SUPABASE_URL, SUPABASE_PUBLISHABLE_KEY e PIZZA_DB_SECRET.")
        self.url = url + "/rest/v1/"
        self.headers = {
            "apikey": key,
            "X-Emilio-Secret": secret,
            "X-Emilio-Mode": "sandbox" if sandbox else "live",
            "Content-Type": "application/json",
            "Cache-Control": "no-store",
        }

    def request(self, table, params=None, method="GET", data=None, prefer="return=representation"):
        query = urlencode(params or {})
        url = self.url + table + ("?" + query if query else "")
        body = json.dumps(data).encode() if data is not None else None
        request = Request(url, data=body, method=method, headers={**self.headers, "Prefer": prefer})
        try:
            with api_open(request, timeout=9) as response:
                raw = response.read()
                return json.loads(raw) if raw else []
        except HTTPError as exc:
            raise StorageError(f"Supabase retornou HTTP {exc.code} em {method} {table}.") from exc
        except (URLError, TimeoutError, ValueError, OSError) as exc:
            raise StorageError("O Supabase está temporariamente indisponível.") from exc

    def profile(self, token_hash):
        rows = self.request("customers", {
            "select": "name,address,phone",
            "token_hash": "eq." + token_hash,
            "expires_at": "gt.now",
        })
        return rows[0] if rows else None

    def save_profile(self, token_hash, name, address, expires_at, phone=""):
        self.request("customers", {"on_conflict": "token_hash"}, "POST", {
            "token_hash": token_hash, "sandbox": self.sandbox,
            "name": name, "address": address, "expires_at": expires_at, "phone": phone,
        }, prefer="resolution=merge-duplicates,return=minimal")

    def delete_profile(self, token_hash):
        self.request("customers", {"token_hash": "eq." + token_hash}, "DELETE", prefer="return=minimal")

    def clear_expired_profiles(self):
        self.request("customers", {"expires_at": "lte.now"}, "DELETE", prefer="return=minimal")
        self.request("privacy_choices", {"expires_at": "lte.now"}, "DELETE", prefer="return=minimal")
        cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
        self.request("orders", {"location_consent_at": "lte." + cutoff.isoformat(), "latitude": "not.is.null"},
                     "PATCH", {"latitude": None, "longitude": None}, prefer="return=minimal")

    def delivery_fee(self):
        rows = self.request("delivery_settings", {"select": "fee", "limit": 1})
        return rows[0]["fee"] if rows else None

    def set_delivery_fee(self, fee):
        self.request("delivery_settings", {"on_conflict": "sandbox"}, "POST",
                     {"sandbox": self.sandbox, "fee": fee}, prefer="resolution=merge-duplicates,return=minimal")

    def privacy_choice(self, browser_hash):
        rows = self.request("privacy_choices", {
            "select": "version,profile,history,created_at,expires_at",
            "browser_hash": "eq." + browser_hash,
            "expires_at": "gt.now", "order": "id.desc", "limit": 1,
        })
        return rows[0] if rows else None

    def record_choice(self, browser_hash, version, source, profile, history):
        return self.request("privacy_choices", method="POST", data={
            "browser_hash": browser_hash, "sandbox": self.sandbox, "version": version,
            "source": source, "profile": profile, "history": history,
        })[0]

    def order(self, column, value):
        rows = self.request("orders", {column: f"eq.{value}", "limit": 1})
        return rows[0] if rows else None

    def history(self, ids):
        if not ids:
            return []
        return self.request("orders", {
            "select": "id,number,created_at,total,paid_at,collected_at,fulfillment,delivery_fee",
            "id": "in.(" + ",".join(ids) + ")",
            "order": "created_at.desc",
            "limit": 50,
        })

    def create_order(self, values):
        # A restrição UNIQUE mantém o mesmo pedido em tentativas simultâneas.
        rows = self.request("orders", {"on_conflict": "request_id"}, "POST",
                            {**values, "sandbox": self.sandbox},
                            prefer="resolution=ignore-duplicates,return=representation")
        if rows:
            return rows[0]
        return self.order("request_id", values["request_id"])

    def update_order(self, order_id, changes, conditions):
        # A condição e a gravação ocorrem no mesmo UPDATE do PostgreSQL.
        rows = self.request("orders", {"id": "eq." + order_id, **conditions}, "PATCH", changes)
        return rows[0] if rows else self.order("id", order_id)

    def queue(self, kitchen, include_online):
        query = {"order": "number.asc", "collected_at": "is.null",
                 "paid_at": "not.is.null" if kitchen else "is.null"}
        if not kitchen:
            if include_online:
                query["or"] = "(channel.eq.counter,checkout_url.not.is.null)"
            else:
                query["channel"] = "eq.counter"
        rows = []
        while True:
            page = self.request("orders", {**query, "limit": 500, "offset": len(rows)})
            rows.extend(page)
            if len(page) < 500:
                return rows
