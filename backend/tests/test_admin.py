"""Focused administration security and public quotation boundary checks."""

import os
from pathlib import Path
import secrets
import tempfile
import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.admin_routes import AdminDenied, admin_router, denied_response
from app.services.admin_auth import (
    AdminSettings, AdminStore, DATABASE_LIMIT_BYTES, HASH_SLOTS, LOGIN_LIMIT,
    SESSION_LIMIT, SESSION_SECONDS, load_admin_settings,
)

ORIGIN = "https://quote.example.test"
PASSWORD = secrets.token_urlsafe(24)
FEATURES = dict.fromkeys(("email_estimate", "manufacturing_quote", "analytics", "campaign_attribution"), False)


class AdminTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name) / "admin"
        self.now = 1800000000
        self.settings = AdminSettings(self.directory, ORIGIN, True)
        self.store = AdminStore(self.directory, clock=lambda: self.now)

    def client(self, *, settings=True, base_url=ORIGIN):
        app = FastAPI()
        app.add_exception_handler(AdminDenied, denied_response)
        app.include_router(admin_router(self.settings if settings else None, lambda: FEATURES, store=self.store))
        return TestClient(app, base_url=base_url)

    def login(self, client, password=PASSWORD, *, origin=ORIGIN):
        return client.post("/admin/login", json={"password": password}, headers={"Origin": origin})

    def test_default_and_invalid_configuration_are_disabled(self):
        for env in (
            {},
            {"ADMIN_ENABLED": "true", "ADMIN_STORAGE_DIR": str(self.directory)},
            {"ADMIN_ENABLED": "true", "ADMIN_STORAGE_DIR": str(self.directory), "ADMIN_ORIGIN": "http://localhost:5173"},
            {"ADMIN_ENABLED": "true", "ADMIN_STORAGE_DIR": str(self.directory), "ADMIN_ORIGIN": ORIGIN + "/"},
            {"ADMIN_ENABLED": "true", "ADMIN_STORAGE_DIR": str(self.directory), "ADMIN_ORIGIN": ORIGIN,
             "COMMERCIAL_STORAGE_DIR": str(self.directory.parent)},
        ):
            with self.subTest(env=env), patch.dict(os.environ, env, clear=True):
                self.assertIsNone(load_admin_settings("production"))
        env = {"ADMIN_ENABLED": "true", "ADMIN_STORAGE_DIR": str(self.directory), "ADMIN_ORIGIN": ORIGIN}
        with patch.dict(os.environ, env, clear=True):
            self.assertEqual(self.settings, load_admin_settings("production"))
        with patch.dict(os.environ, {**env, "ADMIN_ORIGIN": "http://127.0.0.1:5187"}, clear=True):
            self.assertFalse(load_admin_settings("development").secure)

    def test_disabled_and_unprovisioned_stores_remain_unavailable(self):
        for settings in (False, True):
            with self.subTest(settings=settings), self.client(settings=settings) as client:
                self.assertEqual(404, client.get("/admin/session").status_code)
                self.assertEqual(404, client.get("/admin/dashboard").status_code)
                self.assertEqual(404, self.login(client).status_code)
        self.assertFalse(self.directory.exists())
        self.store.provision(PASSWORD)
        with self.client(settings=False) as client:
            self.assertEqual(404, self.login(client).status_code)

    def test_authenticated_dashboard_cookie_and_invalid_password(self):
        self.store.provision(PASSWORD)
        self.assertEqual(0o700, self.directory.stat().st_mode & 0o777)
        database = self.directory / "admin.sqlite3"
        self.assertEqual(0o600, database.stat().st_mode & 0o777)
        self.assertNotIn(PASSWORD.encode(), database.read_bytes())
        with self.client() as client:
            self.assertEqual(401, client.get("/admin/dashboard").status_code)
            self.assertEqual(401, client.get("/admin/session").status_code)
            rejected = self.login(client, "incorrect fixture")
            self.assertEqual(401, rejected.status_code)
            self.assertEqual({"detail": "Sign-in failed."}, rejected.json())
            self.assertNotIn("set-cookie", rejected.headers)
            signed_in = self.login(client)
            self.assertEqual(200, signed_in.status_code)
            cookie = signed_in.headers["set-cookie"]
            for attribute in ("__Host-quote_admin_session=", "HttpOnly", "Secure", "SameSite=strict", "Path=/"):
                self.assertIn(attribute, cookie)
            self.assertEqual("no-store", signed_in.headers["cache-control"])
            self.assertEqual(signed_in.json(), client.get("/admin/session").json())
            dashboard = client.get("/admin/dashboard")
            self.assertEqual("no-store", dashboard.headers["cache-control"])
            self.assertEqual({"quote_api": "responding", "commercial_features": FEATURES}, dashboard.json())
            raw_token = client.cookies.get(self.settings.cookie)
            self.assertNotIn(raw_token.encode(), database.read_bytes())

    def test_csrf_requires_origin_at_login_and_origin_and_token_at_logout(self):
        self.store.provision(PASSWORD)
        with self.client() as client:
            self.assertEqual(403, client.post("/admin/login", json={"password": PASSWORD}).status_code)
            self.assertEqual(403, self.login(client, origin="https://other.example.test").status_code)
            login = self.login(client)
            csrf = login.json()["csrf_token"]
            valid = {"Origin": ORIGIN, "X-Admin-CSRF": csrf}
            for headers in ({"Origin": ORIGIN}, {"X-Admin-CSRF": csrf},
                            {**valid, "X-Admin-CSRF": "0" * 64}, {**valid, "Origin": "https://other.example.test"}):
                self.assertEqual(403, client.post("/admin/logout", headers=headers).status_code)
                self.assertEqual(200, client.get("/admin/session").status_code)
            prior = client.cookies.get(self.settings.cookie)
            logout = client.post("/admin/logout", headers=valid)
            self.assertEqual(204, logout.status_code)
            self.assertIn("Max-Age=0", logout.headers["set-cookie"])
            self.assertFalse(self.store.valid_session(prior))
            self.assertEqual(401, client.get("/admin/dashboard").status_code)

    def test_https_is_enforced_independently_of_supplied_proxy_headers(self):
        self.store.provision(PASSWORD)
        with self.client() as https:
            login = self.login(https)
            self.assertEqual(200, login.status_code)
            token = https.cookies.get(self.settings.cookie)
        headers = {
            "Origin": ORIGIN,
            "X-Forwarded-Proto": "https",
            "Forwarded": "proto=https",
            "Cookie": f"{self.settings.cookie}={token}",
            "X-Admin-CSRF": login.json()["csrf_token"],
        }
        with self.client(base_url="http://quote.example.test") as http:
            with patch("app.admin_routes.password_hash") as hash_password:
                self.assertEqual(403, http.post("/admin/login", json={"password": PASSWORD},
                                                headers=headers).status_code)
                hash_password.assert_not_called()
            self.assertEqual(403, http.get("/admin/session", headers=headers).status_code)
            self.assertEqual(403, http.get("/admin/dashboard", headers=headers).status_code)
            self.assertEqual(403, http.post("/admin/logout", headers=headers).status_code)
        self.assertTrue(self.store.valid_session(token))

    def test_fixation_expiration_and_rotation(self):
        self.store.provision(PASSWORD)
        with self.client() as client:
            client.cookies.set(self.settings.cookie, "a" * 43, domain="quote.example.test", path="/")
            initial = self.login(client)
            first = client.cookies.get(self.settings.cookie, domain="quote.example.test", path="/")
            self.assertNotEqual("a" * 43, first)
            repeated = self.login(client)
            second = client.cookies.get(self.settings.cookie, domain="quote.example.test", path="/")
            self.assertNotEqual(first, second)
            self.assertNotEqual(initial.json(), repeated.json())
            self.assertFalse(self.store.valid_session(first))
            self.now += SESSION_SECONDS
            self.assertEqual(401, client.get("/admin/dashboard").status_code)
            self.assertEqual(200, self.login(client).status_code)
            self.store.provision(secrets.token_urlsafe(24))
            self.assertEqual(401, client.get("/admin/dashboard").status_code)
            self.assertEqual(401, self.login(client).status_code)

    def test_operator_revocation_rejects_sessions_and_in_flight_verifications(self):
        self.store.provision(PASSWORD)
        with self.client() as client:
            self.assertEqual(200, self.login(client).status_code)
            credentials, _ = self.store.begin_login()
            self.store.revoke()
            self.assertEqual(401, client.get("/admin/session").status_code)
            self.assertIsNone(self.store.issue_session(credentials, None))
            self.assertEqual(200, self.login(client).status_code)

    def test_login_limit_is_shared_persistent_and_bounded(self):
        self.store.provision(PASSWORD)
        with patch("app.admin_routes.password_hash", return_value=b"x" * 32) as hash_password:
            with self.client() as client:
                for index in range(LOGIN_LIMIT):
                    response = client.post("/admin/login", json={"password": "incorrect fixture"}, headers={
                        "Origin": ORIGIN, "X-Forwarded-For": f"192.0.2.{index + 1}",
                    })
                    self.assertEqual(401, response.status_code)
            with self.client() as client:
                limited = self.login(client)
                self.assertEqual(429, limited.status_code)
                self.assertEqual("60", limited.headers["retry-after"])
                self.assertEqual(LOGIN_LIMIT, hash_password.call_count)
        self.now += 60
        with self.client() as client:
            self.assertEqual(200, self.login(client).status_code)

    def test_saturated_hash_slots_reject_without_verifying_the_password(self):
        self.store.provision(PASSWORD)
        with HASH_SLOTS, HASH_SLOTS, self.client() as client:
            with patch("app.admin_routes.password_hash") as hash_password:
                response = self.login(client)
                self.assertEqual(429, response.status_code)
                self.assertEqual("1", response.headers["retry-after"])
                hash_password.assert_not_called()

    def test_session_rows_and_database_capacity_are_bounded(self):
        self.store.provision(PASSWORD)
        credentials, _ = self.store.begin_login()
        tokens = [self.store.issue_session(credentials, None) for _ in range(SESSION_LIMIT + 2)]
        self.assertFalse(self.store.valid_session(tokens[0]))
        self.assertTrue(self.store.valid_session(tokens[-1]))
        with self.store.connect() as db:
            self.assertEqual(SESSION_LIMIT, db.execute("SELECT COUNT(*) FROM session").fetchone()[0])
            pages = db.execute("PRAGMA max_page_count").fetchone()[0]
            size = db.execute("PRAGMA page_size").fetchone()[0]
            self.assertEqual(DATABASE_LIMIT_BYTES, pages * size)
        self.now += SESSION_SECONDS
        self.store.issue_session(credentials, None)
        with self.store.connect(readonly=True) as db:
            self.assertEqual(1, db.execute("SELECT COUNT(*) FROM session").fetchone()[0])

    def test_malformed_bodies_and_private_storage_are_rejected(self):
        self.store.provision(PASSWORD)
        with self.client() as client:
            headers = {"Origin": ORIGIN, "Content-Type": "application/json"}
            self.assertEqual(413, client.post("/admin/login", content=b"a" * 2049, headers=headers).status_code)
            self.assertEqual(400, client.post("/admin/login", content=b"{", headers=headers).status_code)
        self.directory.chmod(0o755)
        with self.client() as client:
            self.assertEqual(503, self.login(client).status_code)

    def test_live_app_keeps_admin_and_public_routes_independent_by_default(self):
        from app.main import app
        client = TestClient(app)
        self.assertEqual(200, client.get("/options").status_code)
        self.assertEqual(404, client.get("/admin/dashboard").status_code)


if __name__ == "__main__":
    unittest.main()
