"""Testes locais. Nenhuma credencial ou conexão externa é necessária."""

import hashlib
import hmac
import http.client
import ipaddress
import json
import secrets
import tempfile
import threading
import time
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import Mock, patch

import server
from public_files import FILES
from security import RateLimit, StaffSessions


class SecurityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.http = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.worker = threading.Thread(target=cls.http.serve_forever, daemon=True)
        cls.worker.start()

    @classmethod
    def tearDownClass(cls):
        cls.http.shutdown()
        cls.http.server_close()
        cls.worker.join()

    def setUp(self):
        self.password = secrets.token_urlsafe(24)
        self.db = Mock()
        self.db.queue.return_value = []
        self.db.delivery_fee.return_value = None
        settings = patch.multiple(
            server, db=self.db, STAFF_TOKEN=self.password, STAFF_USER="admin",
            sessions=StaffSessions(), login_limit=RateLimit(5), payment_request=Mock(),
            profile_limit=RateLimit(30), order_limit=RateLimit(30), privacy_limit=RateLimit(30),
            SIGNING_KEY=secrets.token_bytes(32),
        )
        settings.start()
        self.addCleanup(settings.stop)

    def request(self, path, data=None, headers=None, *, status=200, method=None):
        headers = dict(headers or {})
        if data is not None:
            headers.setdefault("Content-Type", "application/json")
            if not isinstance(data, bytes):
                data = json.dumps(data).encode()
        conn = http.client.HTTPConnection(*self.http.server_address, timeout=3)
        try:
            conn.request(method or ("GET" if data is None else "POST"), path, data, headers)
            response = conn.getresponse()
            raw = response.read()
            self.assertEqual(response.status, status, path)
            return response.headers, json.loads(raw) if raw and path.startswith("/api/") else None
        finally:
            conn.close()

    def login(self, **headers):
        data = {"username": "admin", "password": self.password}
        response, body = self.request("/api/staff/login", data, headers)
        cookie = response["Set-Cookie"]
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Strict", cookie)
        self.assertIn("Path=/api/staff", cookie)
        self.assertNotIn(self.password, cookie + str(body))
        return {"Cookie": cookie.split(";")[0], "X-CSRF-Token": body["csrf"]}

    def test_headers_and_https(self):
        headers, _ = self.request("/")
        self.assertIn("geolocation=(self)", headers["Permissions-Policy"])
        self.assertIn("geolocation=()", self.request("/equipe.html")[0]["Permissions-Policy"])
        self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])
        self.assertNotIn("unsafe-inline", headers["Content-Security-Policy"])
        self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
        self.assertNotIn("Strict-Transport-Security", headers)
        with patch.multiple(server, BASE_URL="https://loja.example", PRODUCTION=True,
                            TRUSTED_PROXY=ipaddress.ip_network("127.0.0.1")):
            data = {"username": "admin", "password": self.password}
            forwarded = {"Origin": server.BASE_URL, "Host": "loja.example", "X-Forwarded-Proto": "https"}
            headers, _ = self.request("/api/staff/login", data, forwarded)
            self.assertIn("Secure", headers["Set-Cookie"])
            self.assertEqual(headers["Cache-Control"], "no-store")
            self.assertIn("max-age=", headers["Strict-Transport-Security"])

    def test_session_needs_cookie_and_csrf_and_is_revoked(self):
        path = "/api/staff/pending"
        session = self.login()
        self.request(path, status=401)
        self.request(path, headers={"Cookie": session["Cookie"]}, status=401)
        self.request(path, headers={"X-CSRF-Token": session["X-CSRF-Token"]}, status=401)
        self.db.queue.assert_not_called()
        self.request(path, headers=session)
        self.db.queue.assert_called_once()
        new = self.login(**{"Cookie": session["Cookie"]})
        self.request(path, headers=session, status=401)
        self.request(path, headers=new)
        headers, _ = self.request("/api/staff/logout", {}, new)
        self.assertIn("Max-Age=0", headers["Set-Cookie"])
        self.request(path, headers=new, status=401)

    def test_no_automatic_renewal_or_indefinite_session(self):
        sessions = StaffSessions()
        with patch("security.time.monotonic") as clock:
            clock.return_value = 0
            idle = sessions.start("")
            active = sessions.start("")
            for t in range(60, sessions.LIFETIME, 60):
                clock.return_value = t
                self.assertEqual(sessions.authorize(*idle, poll=True), t < sessions.IDLE)
                self.assertTrue(sessions.authorize(*active))
            clock.return_value = sessions.LIFETIME
            self.assertFalse(sessions.authorize(*active))

    def test_limit_and_recovery(self):
        limit = RateLimit(2)
        with patch("security.time.monotonic") as clock:
            clock.return_value = 0
            self.assertEqual(limit.check("caixa"), 0)
            self.assertEqual(limit.check("caixa"), 0)
            self.assertEqual(limit.check("caixa"), 60)
            self.assertEqual(limit.check("outra origem"), 0)
            clock.return_value = 60
            self.assertEqual(limit.check("caixa"), 0)
        with patch.object(server, "login_limit", RateLimit(1)):
            self.request("/api/staff/login", {}, status=401)
            headers, _ = self.request("/api/staff/login", {}, status=429)
            self.assertGreater(int(headers["Retry-After"]), 0)

    def test_foreign_origin_rejected_before_mutation(self):
        for extra in ({"Origin": "https://outra.example"}, {"Sec-Fetch-Site": "same-site"}):
            self.request("/api/profile", {"profile": None}, extra, status=403)
            self.request("/api/orders", {}, extra, status=403)
            self.request("/api/staff/logout", {}, {**self.login(), **extra}, status=403)
        self.assertEqual(self.db.mock_calls, [])

    def test_invalid_input_has_no_database_side_effect(self):
        self.request("/api/profile", {}, {"Content-Type": "text/plain"}, status=415)
        self.request("/api/profile", b'{"profile":null,"profile":null}', status=400)
        self.request("/api/profile", b'{"profile":NaN}', status=400)
        self.request("/api/profile", {"profile": {"name": "a\x00b"}}, status=400)
        self.request("/api/profile", {"data": "x" * 4096}, status=413)
        self.assertEqual(self.db.mock_calls, [])

    def privacy(self, profile=False, history=False, cookies="", source="settings"):
        expiry = (datetime.now(timezone.utc) + timedelta(days=180)).isoformat()
        choice = {"version": server.PRIVACY_VERSION, "profile": profile, "history": history}
        self.db.record_choice.return_value = {**choice, "created_at": server.now(), "expires_at": expiry}
        headers, body = self.request("/api/profile/privacy", {**choice, "source": source},
                                     {"Cookie": cookies})
        self.db.privacy_choice.return_value = self.db.record_choice.return_value
        self.assertTrue(body["decided"])
        self.assertNotIn("browser_hash", body)
        return headers.get_all("Set-Cookie")

    def test_optional_cookies_require_a_choice(self):
        headers, state = self.request("/api/profile/privacy")
        self.assertNotIn("Set-Cookie", headers)
        self.assertFalse(state["decided"] or state["history"] or state["profile"])
        oid = uuid.uuid4()
        old = {"Cookie": f"emilio_cliente=antigo; emilio_pedidos={oid.hex}"}
        self.assertIsNone(self.request("/api/profile", headers=old)[1]["profile"])
        self.assertEqual(self.request("/api/orders/history", headers=old)[1]["orders"], [])
        self.request("/api/profile", {"profile": {"name": "Exemplo"}}, old, status=403)
        self.request("/api/orders/history", {"ids": [str(oid)]}, old, status=403)
        self.assertEqual(self.db.mock_calls, [])
        with patch.object(server, "create_order", return_value={"orderId": str(oid)}):
            headers, _ = self.request("/api/orders", {}, old, status=201)
        self.assertEqual(len(headers.get_all("Set-Cookie")), 1)
        self.assertIn("emilio_atual=", headers["Set-Cookie"])
        self.assertNotIn("Max-Age", headers["Set-Cookie"])

    def test_consent_is_versioned_and_explicit(self):
        path = "/api/profile/privacy"
        data = {"version": server.PRIVACY_VERSION, "source": "notice", "history": False, "profile": False}
        self.request(path, {**data, "version": "antiga"}, status=409)
        self.request(path, {**data, "history": "false"}, status=400)
        self.request(path, data, {"Origin": "https://outra.example"}, status=403)
        self.db.record_choice.assert_not_called()
        first = self.privacy()[0]
        self.assertIn("HttpOnly", first)
        self.assertIn("Max-Age=15552000", first)
        key = first.split(";")[0].split("=")[1]
        self.db.record_choice.assert_called_once_with(server.profile_key(key), server.PRIVACY_VERSION,
                                                      "settings", False, False)
        for prior in (None, {**data, "profile": True, "version": "antiga"}):
            self.db.privacy_choice.return_value = prior
            self.assertFalse(self.request(path, headers={"Cookie": first.split(";")[0]})[1]["decided"])

    def test_profile_opt_in_and_withdrawal(self):
        choice = self.privacy(profile=True, source="checkout")[0].split(";")[0]
        data = {"profile": {"name": "Exemplo", "address": "Rua de teste"}}
        headers, _ = self.request("/api/profile", data, {"Cookie": choice})
        self.db.save_profile.assert_called_once()
        token = headers["Set-Cookie"].split(";")[0]
        first = choice + "; " + token
        self.db.profile.return_value = data["profile"]
        self.assertEqual(self.request("/api/profile", headers={"Cookie": first})[1], data)
        self.request("/api/orders/history", {"ids": [str(uuid.uuid4())]}, {"Cookie": first}, status=403)
        revoked = self.privacy(cookies=first)
        self.assertTrue(any("emilio_cliente=" in v and "Max-Age=0" in v for v in revoked))
        self.assertTrue(any("emilio_pedidos=" in v and "Max-Age=0" in v for v in revoked))
        self.db.delete_profile.assert_called_once_with(server.profile_key(token.split("=")[1]))
        self.assertIsNone(self.request("/api/profile", headers={"Cookie": first})[1]["profile"])
        self.request("/api/profile", data, {"Cookie": first}, status=403)

    def delivery(self):
        return {"requestId": str(uuid.uuid4()), "items": [{"id": "calabresa", "quantity": 1}],
                "name": "Cliente de teste", "phone": "(91) 99999-9999", "fulfillment": "delivery",
                "method": "pix", "deliveryFee": None, "address": "Rua de teste, 10"}

    def test_delivery_validation_and_consent(self):
        data = self.delivery()
        point = {"latitude": -1.4, "longitude": -48.4}
        gps = {"location": point, "locationConsent": True, "locationVersion": server.PRIVACY_VERSION}
        for change in ({"phone": ""}, {"phone": "123"}, {"address": " "}, {"location": point},
                       {**gps, "locationConsent": "true"}, {**gps, "locationVersion": "antiga"},
                       {**gps, "fulfillment": "pickup"}, {**gps, "location": {**point, "latitude": 91}},
                       {**gps, "location": {**point, "longitude": False}}):
            self.request("/api/orders", {**data, **change}, status=400)
        self.db.create_order.assert_not_called()
        self.assertEqual(server.fulfillment_input(data)["phone"], "91999999999")
        self.assertNotIn("latitude", server.fulfillment_input(data))
        self.assertEqual(server.fulfillment_input({**data, "fulfillment": "pickup", "phone": ""})[
            "delivery_address"], "")

    def test_quote_before_payment_and_limited_location_access(self):
        data = {**self.delivery(), "address": "", "location": {"latitude": 1.25, "longitude": 2.75},
                "locationConsent": True, "locationVersion": server.PRIVACY_VERSION}
        row = {"number": 10, "created_at": server.now(), "paid_at": None,
               "collected_at": None, "checkout_url": None}
        def apply_changes(values):
            row.update(values)
            return row
        self.db.create_order.side_effect = apply_changes
        self.db.order.return_value = row
        self.db.update_order.side_effect = lambda oid, values, filters: apply_changes(values)
        with patch.object(server, "online_methods", return_value={"pix": "PagBank"}):
            headers, receipt = self.request("/api/orders", data, status=201)
        server.payment_request.assert_not_called()
        self.assertTrue(row["location_consent_at"])
        self.assertTrue(receipt["hasLocation"])
        self.assertTrue({"location", "phone", "address", "latitude"}.isdisjoint(receipt))
        self.assertNotIn("location", server.staff_order(row))
        auth = self.login()
        path = "/api/staff/orders/" + row["id"]
        revoke = "/api/orders/" + row["id"] + "/remove-location"
        self.request(revoke, {}, status=403)
        self.request(path + "/fee", {"fee": 500}, status=401)
        self.request(path + "/confirm", {}, auth, status=409)
        self.request(path + "/collect", {}, auth, status=409)
        self.db.update_order.assert_not_called()
        self.request(path + "/fee", {"fee": 500}, auth)
        self.assertEqual(row["total"], 5499)
        self.assertIsNone(row["paid_at"])
        self.request(path + "/fee", {"fee": 0}, auth, status=409)
        self.request(path + "/confirm", {}, auth)
        self.assertEqual(server.staff_order(row)["location"], data["location"])
        self.request(revoke, {}, {"Cookie": headers["Set-Cookie"].split(";")[0]})
        self.assertIsNone(row["latitude"])
        self.assertIsNone(row["longitude"])
        self.request(path + "/collect", {}, auth)
        self.assertEqual(row["phone"], "")
        self.assertNotIn("phone", server.staff_order(row))

    def test_fee_settings_and_online_amount(self):
        auth = self.login()
        path = "/api/staff/delivery-fee"
        self.request(path, {"fee": 500}, status=401)
        for invalid in (True, -1, 1000000, 1.5):
            self.request(path, {"fee": invalid}, auth, status=400)
        for fee in (None, 0, 500):
            self.request(path, {"fee": fee}, auth)
            self.db.set_delivery_fee.assert_called_with(fee)
        self.db.delivery_fee.return_value = 500
        data = self.delivery()
        self.request("/api/orders", data, status=409)
        data["deliveryFee"] = 500
        oid, _, method, items, total, *_ = server.order_input(data)
        self.assertEqual(total, 5499)
        result = {"id": "CHEC_test", "links": [{"rel": "PAY", "href": "https://checkout.pagbank.com.br"}]}
        server.payment_request.return_value = result
        server.pagbank_checkout({**data, "id": oid, "method": method, "items": items, "delivery_fee": 500})
        body = server.payment_request.call_args.args[2]
        self.assertEqual(sum(i["quantity"] * i["unit_amount"] for i in body["items"]), total)
        self.assertNotIn(data["phone"], str(body))
        self.assertNotIn(data["address"], str(body))

    def test_order_history_uses_private_cookie_and_returns_only_summaries(self):
        oid = str(uuid.uuid4())
        consent = self.privacy(history=True)[0].split(";")[0]
        auth = {"Cookie": consent}
        with patch.object(server, "create_order", return_value={"orderId": oid}):
            headers, _ = self.request("/api/orders", {}, auth, status=201)
        cookie = next(v for v in headers.get_all("Set-Cookie") if v.startswith("emilio_pedidos="))
        self.assertIn("HttpOnly", cookie)
        self.assertIn("Path=/api/orders", cookie)
        self.db.history.return_value = [{
            "id": oid, "number": 1, "name": "Exemplo", "checkout_url": "privado",
            "created_at": server.now(), "total": 3800, "paid_at": None, "collected_at": None,
        }]
        _, data = self.request("/api/orders/history", headers={"Cookie": consent + "; " + cookie.split(";")[0]})
        self.db.history.assert_called_once_with([oid])
        self.assertEqual(set(data["orders"][0]), {
            "orderId", "number", "total", "createdAt", "status", "collectedAt",
            "fulfillment", "deliveryFee",
        })
        self.request("/api/orders/history", {"ids": ["inválido"]}, auth, status=400)
        self.request("/api/orders/history", {"ids": [oid]}, auth, status=403)
        auth["Cookie"] += "; " + cookie.split(";")[0]
        migrated, _ = self.request("/api/orders/history", {"ids": [oid]}, auth)
        self.assertIn("HttpOnly", migrated["Set-Cookie"])

    def test_catalog_and_order_variants(self):
        products = json.loads((server.PUBLIC / "menu.json").read_text())
        self.assertEqual(len(products), len({p["id"] for p in products}))
        self.assertEqual(len(products), len({(p["name"], p["variant"]) for p in products}))
        for p in products:
            with self.subTest(product=p["id"]):
                self.assertIs(type(p["price"]), int)
                self.assertGreater(p["price"], 0)
                if "previousPrice" in p:
                    self.assertGreater(p["previousPrice"], p["price"])
                if p.get("image"):
                    self.assertTrue((server.PUBLIC / p["image"].lstrip("/")).is_file())
                data = {**self.delivery(), "fulfillment": "pickup",
                        "items": [{"id": p["id"], "quantity": 3, "price": 1}]}
                lines, total = server.order_input(data)[3:5]
                self.assertEqual(total, 3 * p["price"])
                self.assertIn(p["variant"], lines[0]["name"])
                self.assertIn(p["name"], lines[0]["name"])

    def test_minimum_excludes_delivery_and_stale_subtotal(self):
        data = {**self.delivery(), "deliveryFee": 1500,
                "items": [{"id": "garoto-1000", "quantity": 1}]}
        self.db.delivery_fee.return_value = 1500
        self.request("/api/orders", data, status=400)
        data["items"].append({"id": "pepsi-1000", "quantity": 1})
        self.request("/api/orders", {**data, "subtotal": 2100}, status=409)
        self.db.create_order.assert_not_called()
        lines, total = server.order_input({**data, "subtotal": 2000})[3:5]
        self.assertEqual(total, 3500)
        self.assertEqual([line["name"] for line in lines], ["Garoto 1 L", "Pepsi 1 L"])

    def test_server_calculates_total_and_protects_online_orders(self):
        data = {"requestId": str(uuid.uuid4()), "method": "pix", "name": "Exemplo",
                "items": [{"id": "calabresa", "quantity": 2, "price": 1}]}
        self.assertEqual(server.order_input(data)[4], 9998)
        oid = str(uuid.uuid4())
        self.db.order.return_value = {"channel": "online", "paid_at": None}
        auth = {"Authorization": "Bearer " + self.password}
        for action in ("confirm", "collect"):
            self.request(f"/api/staff/orders/{oid}/{action}", {}, auth, status=409)
        self.db.update_order.assert_not_called()

    def test_pagbank_requires_signature_and_verified_amount_once(self):
        oid = str(uuid.uuid4())
        row = {"id": oid, "provider": "PagBank", "channel": "online", "method": "pix",
               "total": 3800, "paid_at": None, "checkout_id": "CHEC_test", "sandbox": True}
        self.db.order.return_value = row
        self.db.update_order.side_effect = lambda key, values, filters: row.update(values)
        resource = {"id": "ORDE_test", "reference_id": oid}
        charge = {"id": "CHAR_test", "status": "PAID", "payment_method": {"type": "PIX"},
                  "amount": {"value": 3700, "currency": "BRL"}}
        server.payment_request.return_value = {**resource, "charges": [charge]}
        body = json.dumps(resource).encode()
        with patch.object(server, "PAGBANK_TOKEN", secrets.token_hex(16)):
            sign = hashlib.sha256(server.PAGBANK_TOKEN.encode() + b"-" + body).hexdigest()
            headers = {"x-authenticity-token": sign}
            self.request("/api/pagbank", body, status=401)
            server.payment_request.assert_not_called()
            self.request("/api/pagbank", body, headers)
            self.db.update_order.assert_not_called()
            charge["amount"]["value"] = 3800
            for field, wrong in (("status", "DECLINED"), ("payment_method", {"type": "DEBIT_CARD"}),
                                 ("amount", {"value": 3800, "currency": "USD"}),
                                 ("amount", {"value": 3800, "currency": "BRL", "summary": {"refunded": 10}})):
                server.payment_request.return_value = {**resource, "charges": [{**charge, field: wrong}]}
                self.request("/api/pagbank", body, headers)
            for wrong in ({"reference_id": str(uuid.uuid4())}, {"checkout_id": "CHEC_outro"}):
                server.payment_request.return_value = {**resource, "charges": [charge], **wrong}
                self.request("/api/pagbank", body, headers)
            server.payment_request.return_value = {**resource, "charges": [charge]}
            with patch.object(server, "SANDBOX", False):
                self.request("/api/pagbank", body, headers)
            self.db.update_order.assert_not_called()
            self.request("/api/pagbank", body, headers)
            self.request("/api/pagbank", body, headers)
            self.db.update_order.assert_called_once()
            self.assertIsNotNone(row["paid_at"])


    def test_allowlisted_files_and_protected_paths_including_head(self):
        for name in FILES:
            headers, _ = self.request("/" + name)
            self.assertGreater(int(headers["Content-Length"]), 0)
            self.assertEqual(headers["X-Frame-Options"], "DENY")
            self.assertEqual(headers["Referrer-Policy"], "no-referrer")
            self.assertNotIn("Access-Control-Allow-Origin", headers)
            if name.startswith("equipe."):
                self.assertEqual(headers["Cache-Control"], "no-store")
        for path in (".env", ".git/config", ".gitignore", ".gitmodules", ".rgignore", "AGENTS.md", "SECURITY.md",
                     "server.py", "security.py", "storage.py", "config.py", "supabase/", "tests/", "docs/",
                     "logs/", "backups/", "img/", "fonts/", "index.html.old", "img/%2e%2e/.env", "../server.py",
                     "%2eenv", "index.html/.", "equipe.html%00", "img/../index.html", "img//chef.webp"):
            for method in ("GET", "HEAD"):
                self.request("/" + path, status=404, method=method)
        self.assertEqual(self.request("/index.html", method="HEAD")[0]["Content-Length"],
                         self.request("/?v=1")[0]["Content-Length"])

    def test_no_unknown_static_files_or_links(self):
        with tempfile.TemporaryDirectory() as base:
            folder = Path(base) / "public"
            folder.mkdir()
            outside = Path(base) / "chef.webp"
            outside.write_bytes(secrets.token_bytes(16))
            (folder / "index.html").symlink_to(outside)
            (folder / "img").symlink_to(base)
            (folder / "config.js").write_text("teste")
            with patch.object(server, "PUBLIC", folder):
                for name in ("index.html", "img/chef.webp", "config.js"):
                    self.request("/" + name, status=404)
            with patch.object(server, "PUBLIC", folder / "img"):
                self.request("/index.html", status=404)

    def test_proxy_origin_and_staff_disabled(self):
        proxy = {"X-Forwarded-Proto": "https", "Host": "loja.example"}
        self.assertNotIn("Strict-Transport-Security", self.request("/", headers=proxy)[0])
        with patch.multiple(server, PRODUCTION=True, BASE_URL="https://loja.example"):
            self.request("/", headers=proxy, status=403)
            with patch.object(server, "TRUSTED_PROXY", ipaddress.ip_network("127.0.0.1")):
                self.request("/", headers={**proxy, "Host": "outra.example"}, status=403)
                self.request("/", headers={**proxy, "X-Forwarded-Proto": "http"}, status=403)
                self.request("/api/staff/login", {}, proxy, status=403)
                self.request("/api/staff/login", {}, {**proxy, "Origin": "https://outra.example"}, status=403)
                self.request("/api/staff/login", {}, {**proxy, "Origin": server.BASE_URL}, status=401)
        with patch.object(server, "STAFF_TOKEN", ""):
            self.request("/api/staff/login", {"username": "admin", "password": ""}, status=401)
            self.request("/api/staff/kitchen", headers={"Authorization": "Bearer "}, status=401)
        self.db.queue.assert_not_called()

    def test_production_command_needs_interactive_login_before_database_access(self):
        with patch.multiple(server, PRODUCTION=True, configure=Mock(), Settings=Mock()), \
                patch.object(server.sys, "argv", ["server.py", "confirmar", "10"]), \
                patch.object(server.sys.stdin, "isatty", return_value=True), \
                patch.object(server.sys.stdout, "isatty", return_value=True), \
                patch("server.getpass.getpass", return_value="incorreta"), \
                patch("server.sys.stderr"):
            server.Settings.load.return_value.port = 3000
            with self.assertRaises(SystemExit):
                server.main()
            self.db.order.assert_not_called()

    def test_technical_errors_are_sanitized(self):
        unique = secrets.token_hex(24)
        headers = {"Authorization": "Bearer " + unique, "Cookie": "abc=" + unique}
        for failure, expected in ((server.StorageError(unique), 503), (RuntimeError(unique), 500)):
            self.db.delivery_fee.side_effect = failure
            with self.assertLogs("pizzaria", level="INFO") as log:
                response, body = self.request("/api/config?trace=" + unique, headers=headers, status=expected)
                self.request("/nao-existe?" + unique, method="PATCH", status=501)
            output = str(log.output) + str(response) + str(body)
            self.assertNotIn(unique, output)
            self.assertNotIn("Traceback", output)
            self.assertIn("status=" + str(expected), output)
            self.assertEqual(response["Cache-Control"], "no-store")
        self.assertEqual(set(body), {"error"})

    def test_receipt_access_is_signed_scoped_and_time_limited(self):
        oid = str(uuid.uuid4())
        path = "/api/orders/" + oid
        forged = {"Cookie": "emilio_atual=" + uuid.UUID(oid).hex}
        self.request(path, status=404)
        self.request(path, headers=forged, status=404)
        self.request(path + "/remove-location", {}, forged, status=403)
        self.db.order.assert_not_called()
        data = self.delivery()
        self.db.create_order.side_effect = lambda values: {
            **values, "id": oid, "number": 10, "created_at": server.now(), "paid_at": None,
            "collected_at": None, "checkout_url": None,
        }
        response, receipt = self.request("/api/orders", data, status=201)
        self.db.order.return_value = self.db.create_order.side_effect(self.db.create_order.call_args.args[0])
        cookie = response["Set-Cookie"].split(";")[0]
        auth = {"Cookie": cookie}
        self.request(path, headers={"Cookie": cookie[:-1] + ("a" if cookie[-1] != "a" else "b")}, status=404)
        self.request("/api/orders/" + str(uuid.uuid4()), headers=auth, status=404)
        self.request(path, headers={"Cookie": cookie.replace("atual=", "pedidos=")}, status=404)
        with patch.object(server, "SANDBOX", False):
            self.request(path, headers=auth, status=404)
        with patch("server.time.time", return_value=time.time() + 86410):
            self.request(path, headers=auth, status=404)
        self.db.order.assert_not_called()
        for value in (oid, "atual"):
            _, body = self.request("/api/orders/receipt", headers={**auth, "X-Order-Id": value})
            self.assertEqual(body, receipt)
        self.request("/api/orders/remove-location", {"orderId": oid}, auth)
        redirect, _ = self.request("/api/payments/return?order=" + oid, headers=auth, status=303)
        self.assertEqual(redirect["Location"], "/#pedido=atual")
        self.assertNotIn(oid, redirect["Location"])

    def test_history_cannot_be_transferred_to_another_browser(self):
        oid = str(uuid.uuid4())
        original = self.privacy(history=True)[0].split(";")[0]
        with patch.object(server, "create_order", return_value={"orderId": oid}):
            response, _ = self.request("/api/orders", {}, {"Cookie": original}, status=201)
        signed = response.get_all("Set-Cookie")[1].split(";")[0]
        other = self.privacy(history=True)[0].split(";")[0]
        for consent in (other, ""):
            auth = {"Cookie": signed + "; " + consent}
            self.request("/api/orders/" + oid, headers=auth, status=404)
            self.assertEqual(self.request("/api/orders/history", headers=auth)[1]["orders"], [])
        self.db.order.assert_not_called()
        self.db.history.assert_not_called()

    def test_checkout_url_validation_and_environment(self):
        oid = str(uuid.uuid4())
        row = {"id": oid, "method": "pix", "items": []}
        for url in ("https://usuario@checkout.pagbank.com.br", "http://checkout.pagbank.com.br",
                    "https://checkout.pagbank.com.br.outro.example", "https://checkout.pagbank.com.br:8443"):
            server.payment_request.return_value = {"id": "CHEC_test", "links": [{"rel": "PAY", "href": url}]}
            with self.assertRaises(server.Problem):
                server.pagbank_checkout(row)
        sandbox_url = "https://sandbox.mercadopago.com.br/checkout"
        server.payment_request.return_value = {"collector_id": 123, "sandbox_init_point": sandbox_url,
                                               "init_point": "https://www.mercadopago.com.br/checkout"}
        self.assertEqual(server.create_preference(row), (sandbox_url, "123"))
        self.assertNotIn(oid, str(server.payment_request.call_args.args[2]["back_urls"]))
        with patch.object(server, "SANDBOX", False):
            self.assertNotEqual(server.create_preference(row)[0], sandbox_url)

    def test_mp_notification_checks_account_amount_environment_and_duplicates(self):
        oid = str(uuid.uuid4())
        row = {"id": oid, "channel": "online", "provider": "Mercado Pago", "paid_at": None,
               "total": 4999, "method": "pix", "collector_id": "321", "sandbox": True}
        answer = {"external_reference": oid, "id": 456, "status": "approved", "transaction_amount": 49.99,
                  "currency_id": "BRL", "collector_id": 321, "payment_type_id": "bank_transfer",
                  "payment_method_id": "pix", "live_mode": False}
        self.db.order.return_value = row
        self.db.update_order.side_effect = lambda key, values, filters: row.update(values)
        path = "/api/payments/webhook?data.id=456"
        secret = secrets.token_hex(32)
        def headers(offset=0):
            stamp = int(time.time()) + offset
            manifest = f"id:456;request-id:req;ts:{stamp};"
            signature = hmac.digest(secret.encode(), manifest.encode(), "sha256").hex()
            return {"x-request-id": "req", "x-signature": f"ts={stamp},v1={signature}"}
        data = {"type": "payment", "data": {"id": "456"}}
        with patch.multiple(server, MP_SECRET=secret, MP_TOKEN=secrets.token_hex(24), BASE_URL="https://loja.example"):
            for invalid in ({}, headers(-310), headers(310), {**headers(), "x-request-id": "novo"},
                            {"x-signature": headers()["x-signature"] + ",v1=extra"}):
                self.request(path, data, invalid, status=401)
            self.request(path + "&data.id=456", data, headers(), status=401)
            self.request(path, {**data, "data": {"id": "123"}}, headers())
            server.payment_request.assert_not_called()
            for field, incorrect in (("currency_id", "USD"), ("collector_id", 322), ("transaction_amount", 50),
                                     ("transaction_amount_refunded", 1), ("live_mode", True),
                                     ("payment_method_id", "boleto"), ("status", "pending"),
                                     ("external_reference", str(uuid.uuid4())), ("id", 789)):
                server.payment_request.return_value = {**answer, field: incorrect}
                self.request(path, data, headers())
            self.db.update_order.assert_not_called()
            server.payment_request.return_value = answer
            self.request(path, data, headers())
            self.request(path, data, headers())
            self.db.update_order.assert_called_once()
            self.assertEqual(row["payment_id"], "456")
            self.assertEqual(self.db.update_order.call_args.args[2]["paid_at"], "is.null")


if __name__ == "__main__":
    unittest.main()
