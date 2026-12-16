"""Testes locais. Nenhuma credencial ou conexão externa é necessária."""

import hashlib
import http.client
import json
import os
import secrets
import threading
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from http.server import ThreadingHTTPServer
from unittest.mock import Mock, patch

from security import RateLimit, StaffSessions

with patch.dict(os.environ, {}, clear=True), patch("storage.load_environment"), patch("storage.Supabase"):
    import server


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
        settings = patch.multiple(
            server, db=self.db, STAFF_TOKEN=self.password, STAFF_USER="admin",
            sessions=StaffSessions(), login_limit=RateLimit(5), payment_request=Mock(),
            profile_limit=RateLimit(30), order_limit=RateLimit(30),
        )
        settings.start()
        self.addCleanup(settings.stop)

    def request(self, path, data=None, headers=None, *, status=200):
        headers = dict(headers or {})
        if data is not None:
            headers.setdefault("Content-Type", "application/json")
            if not isinstance(data, bytes):
                data = json.dumps(data).encode()
        conn = http.client.HTTPConnection(*self.http.server_address, timeout=3)
        try:
            conn.request("GET" if data is None else "POST", path, data, headers)
            response = conn.getresponse()
            raw = response.read()
            self.assertEqual(response.status, status, path)
            return response.headers, json.loads(raw) if path.startswith("/api/") else None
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
        self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])
        self.assertNotIn("unsafe-inline", headers["Content-Security-Policy"])
        self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
        self.assertNotIn("Strict-Transport-Security", headers)
        with patch.object(server, "BASE_URL", "https://loja.example"):
            data = {"username": "admin", "password": self.password}
            headers, _ = self.request("/api/staff/login", data, {"Origin": server.BASE_URL})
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
        })
        self.request("/api/orders/history", {"ids": ["inválido"]}, auth, status=400)
        migrated, _ = self.request("/api/orders/history", {"ids": [oid]}, auth)
        self.assertEqual(migrated["Set-Cookie"].split(";")[0], cookie.split(";")[0])

    def test_server_calculates_total_and_protects_online_orders(self):
        data = {"requestId": str(uuid.uuid4()), "method": "pix", "name": "Exemplo",
                "items": [{"id": "calabresa", "quantity": 2, "price": 1}]}
        self.assertEqual(server.order_input(data)[4], 7600)
        oid = str(uuid.uuid4())
        self.db.order.return_value = {"channel": "online", "paid_at": None}
        auth = {"Authorization": "Bearer " + self.password}
        for action in ("confirm", "collect"):
            self.request(f"/api/staff/orders/{oid}/{action}", {}, auth, status=409)
        self.db.update_order.assert_not_called()

    def test_pagbank_requires_signature_and_verified_amount_once(self):
        oid = str(uuid.uuid4())
        row = {"id": oid, "provider": "PagBank", "channel": "online", "method": "pix",
               "total": 3800, "paid_at": None}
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
            self.request("/api/pagbank", body, headers)
            self.request("/api/pagbank", body, headers)
            self.db.update_order.assert_called_once()
            self.assertIsNotNone(row["paid_at"])


if __name__ == "__main__":
    unittest.main()
