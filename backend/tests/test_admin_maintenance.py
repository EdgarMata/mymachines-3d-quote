"""Private aggregate inventory and audit coverage with synthetic local data."""

from dataclasses import replace
import os
from pathlib import Path
import secrets
import sqlite3
import tempfile
import time
import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.admin_routes import AdminDenied, admin_router, denied_response
from app.services.admin_auth import AdminSettings, AdminStore, session_key
from app.services.commercial_analytics import AnalyticsStore
from app.services.commercial_features import CommercialFeatures
from app.services.configuration_models import Configuration
from app.services.configuration_store import ConfigurationStore, export_digest
from app.services.estimate_inputs import canonical_json, digest
from app.services.estimate_store import EstimateStore
from app.services.lead_requests import public_options
from app.services.managed_profiles import initialize_profiles
from app.services.temp_storage import workspace
from test_configuration_management import example

ORIGIN = "http://127.0.0.1:5187"
PREFERENCES = {
    "estimate_retention_seconds": 86401, "manufacturing_retention_seconds": 7776000,
    "manufacturing_bytes": 256 * 1024**2 + 1, "commercial_database_bytes": 512 * 1024**2 + 1,
    "temporary_retention_seconds": 3601, "temporary_cleanup_interval_seconds": 301,
}


class MaintenanceTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.now = int(time.time())
        self.features = CommercialFeatures(storage_dir=self.root / "commercial", analytics_storage_dir=self.root / "analytics")
        self.settings = AdminSettings(self.root / "auth", ORIGIN, False)
        self.auth = AdminStore(self.settings.directory)
        self.password = secrets.token_urlsafe(27)
        self.auth.provision(self.password)

    def client(self, configuration=None, environment="development"):
        app = FastAPI()
        app.add_exception_handler(AdminDenied, denied_response)
        app.include_router(admin_router(self.settings, lambda: public_options(self.features, readonly=True), store=self.auth,
                                        configuration=configuration, operational_features=lambda: self.features,
                                        environment=environment, storage_root=lambda: self.root))
        client = TestClient(app, base_url=ORIGIN)
        self.addCleanup(client.close)
        return client

    def sign_in(self, client):
        response = client.post("/admin/login", headers={"Origin": ORIGIN}, json={"password": self.password})
        self.assertEqual(response.status_code, 200)
        return {"Origin": ORIGIN, "X-Admin-CSRF": response.json()["csrf_token"]}

    def test_requires_session_and_reads_do_not_create_disabled_or_missing_storage(self):
        config = ConfigurationStore(self.root / "config")
        client = self.client(config)
        paths = ("/admin/storage", "/admin/security", "/admin/security/audit")
        for path in paths:
            response = client.get(path)
            self.assertEqual(response.status_code, 401)
            self.assertEqual(response.headers["cache-control"], "no-store")
        self.sign_in(client)
        for path in paths:
            response = client.get(path)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.headers["cache-control"], "no-store")
            self.assertEqual(client.post(path).status_code, 405)
        inventory = client.get(paths[0]).json()
        self.assertEqual(inventory["stores"]["authentication"]["status"], "available")
        for key in ("configuration", "commercial", "analytics"):
            self.assertEqual(inventory["stores"][key]["status"], "unavailable")
        self.assertEqual(inventory["profiles"]["status"], "disabled")
        self.assertEqual(inventory["backup"], "unknown")
        self.assertEqual(client.get(paths[2]).json()["status"], "unavailable")
        for directory in (config.directory, self.features.storage_dir, self.features.analytics_storage_dir, self.root / "tmp"):
            self.assertFalse(directory.exists())

    def test_measures_nested_payloads_once_and_counts_only_eligible_expiry(self):
        legacy = ConfigurationStore(self.root / "config")
        legacy.bootstrap(Configuration.model_validate(example()))
        initialize_profiles(legacy)
        config = ConfigurationStore(legacy.directory, profile_management=True)
        self.features = replace(self.features, analytics=True)
        with patch.dict(os.environ, {"APP_ENV": "development"}):
            AnalyticsStore(self.features).record(("application_visit",), "synthetic-run", now=self.now)
        contents = b"synthetic contents"
        with EstimateStore(self.features).connect() as db:
            db.execute("INSERT INTO configuration_revisions VALUES ('revision', 'digest')")
            for target in ("eligible", "odoo", "email"):
                db.execute("INSERT INTO lead_requests VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", (
                    target, target, "manufacturing_quote", "synthetic@example.test", target, target,
                    1, 2, "revision", None, "{}", "{}",
                ))
                db.execute("INSERT INTO manufacturing_files VALUES (?,?,?,?,?)",
                           (target, "", len(contents), 2, contents))
                if target != "eligible":
                    db.execute("INSERT INTO delivery_events(id,request_id,target,status,prepared_payload) VALUES (?,?,?,?,?)",
                               (target, target, target, "manual_review", "private-test-payload"))
        client = self.client(config)
        self.sign_in(client)
        with workspace(self.root, "slicer") as active:
            response = client.get("/admin/storage")
            self.assertTrue(active.is_dir())
        report = response.json()
        self.assertEqual(len(report["volumes"]), 1)
        self.assertEqual(report["temporary"]["slicer"]["workspace_count"], 1)
        self.assertFalse(report["temporary"]["slicer"]["partial"])
        self.assertGreater(report["profiles"]["bytes"], 0)
        self.assertGreater(report["profiles"]["versions"]["used"], 0)
        self.assertEqual(report["profiles"]["qualifications"], {"used": 0, "limit": 512})
        self.assertEqual(report["stores"]["configuration"]["revisions"], {"used": 1, "limit": 128})
        self.assertEqual(report["stores"]["configuration"]["audit"], {"used": 1, "limit": 1024})
        self.assertGreater(report["stores"]["configuration"]["main_bytes"], report["profiles"]["bytes"])
        self.assertEqual(report["manufacturing"]["bytes"], len(contents) * 3)
        commercial = report["stores"]["commercial"]
        self.assertGreater(commercial["main_bytes"], report["manufacturing"]["bytes"])
        self.assertEqual(commercial["eligible"], {"snapshots": 0, "requests": 1, "manufacturing_files": 2})
        self.assertGreaterEqual(commercial["allocated_page_bytes"], commercial["free_page_bytes"])
        self.assertEqual(commercial["journal_bytes"], 0)
        self.assertNotIn(str(self.root), response.text)
        self.assertNotIn("private-test-payload", response.text)
        self.assertNotIn("synthetic@", response.text)
        with EstimateStore(self.features).connect(readonly=True) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM lead_requests").fetchone()[0], 3)

    def test_inventory_leaves_unsafe_directories_unread_and_caps_workspace_census(self):
        directory = self.root / "target"
        directory.mkdir(mode=0o700)
        self.features.storage_dir.symlink_to(directory, target_is_directory=True)
        with workspace(self.root, "slicer") as active:
            for index in range(140):
                (active.parent / f"mmquote-v1-{index:08d}").mkdir()
            client = self.client()
            self.sign_in(client)
            result = client.get("/admin/storage").json()
            self.assertEqual(result["stores"]["commercial"]["status"], "unavailable")
            self.assertTrue(result["temporary"]["slicer"]["partial"])
            self.assertLessEqual(result["temporary"]["slicer"]["workspace_count"], 128)
            self.assertEqual(list(directory.iterdir()), [])

    def test_security_and_paginated_audit_exclude_credentials_and_private_metadata(self):
        config = ConfigurationStore(self.root / "config")
        active = config.bootstrap(Configuration.model_validate(example()))
        draft = config.new_draft(active.id, "private-test-description")
        config.validate_draft(draft.token)
        with config.connect(write=True) as db:
            db.execute("INSERT INTO audit (action,actor,at) VALUES (?,?,?)", ("private-action", "private@example.test", self.now))
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("INSERT OR REPLACE INTO audit (id,action,actor,at) VALUES (1,'erase','other',0)")
        client = self.client(config, environment="production")
        headers = self.sign_in(client)
        with self.auth.connect() as db:
            db.execute("INSERT INTO session VALUES (?,?)", (session_key(secrets.token_urlsafe(32)), self.now - 1))
        with patch.dict(os.environ, {"APP_ENV": "production"}):
            response = client.get("/admin/security")
        result = response.json()
        self.assertEqual(result["administration"]["sessions"], {"active": 1, "expired": 1})
        self.assertEqual(result["limits"]["upload_bytes"], 50 * 1024**2)
        self.assertFalse(result["features"]["analytics"]["effective"])
        self.assertEqual(result["deployment_verification"], "unknown")
        self.assertNotIn(headers["X-Admin-CSRF"], response.text)
        self.assertNotIn(self.password, response.text)
        audit = client.get("/admin/security/audit?limit=2")
        self.assertEqual(audit.json()["next_offset"], 2)
        self.assertEqual(audit.json()["events"][0]["actor"], "unknown")
        self.assertEqual(audit.json()["events"][0]["action"], "unknown")
        self.assertNotIn("private", audit.text)
        self.assertNotIn(draft.token, audit.text)
        older = client.get("/admin/security/audit?limit=2&offset=2").json()
        self.assertEqual([row["action"] for row in older["events"]], ["draft_create", "bootstrap"])
        self.assertIsNone(older["next_offset"])
        self.assertEqual(client.get("/admin/security/audit?limit=100").status_code, 422)

    def test_storage_preferences_preserve_history_and_do_not_apply_on_activation(self):
        raw = example()
        config = Configuration.model_validate(raw)
        store = ConfigurationStore(self.root / "config")
        active = store.bootstrap(config)
        portable = store.export()
        legacy = config.model_dump(mode="json", exclude_none=True)
        self.assertEqual(legacy["storage"], {"schema_version": 1})
        canonical = {"format_version": 1, "configuration": legacy, "profile_hashes": portable.profile_hashes}
        self.assertEqual(active.digest, digest(canonical_json(canonical).encode()))
        self.assertEqual(export_digest(config, portable.profile_hashes), active.digest)
        client = self.client(store)
        headers = self.sign_in(client)
        path = "/admin/configuration"
        before = client.get("/admin/storage").json()["effective"]
        draft = client.post(path + "/draft", json={"active_id": active.id}, headers=headers).json()
        reduced = {**PREFERENCES, "commercial_database_bytes": 128 * 1024}
        raw["storage"]["preferences"] = reduced
        body = {"token": draft["token"], "configuration": raw, "structured": True}
        self.assertEqual(client.put(path + "/draft", json=body, headers={"Origin": ORIGIN}).status_code, 403)
        self.assertEqual(client.put(path + "/draft", json=body,
                                    headers={**headers, "Origin": "https://other.example.test"}).status_code, 403)
        saved = client.put(path + "/draft", json=body, headers=headers)
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertEqual(client.put(path + "/draft", json=body, headers=headers).status_code, 409)
        validated = client.post(path + "/validate", json={"token": saved.json()["token"]}, headers=headers).json()
        self.assertEqual(client.post(path + "/activate", json={"token": validated["token"]}, headers=headers).status_code, 200)
        self.assertEqual(store.export().configuration.storage.preferences.model_dump(), reduced)
        self.assertEqual(store.export(active.id), portable)
        self.assertEqual(client.get("/admin/storage").json()["effective"], before)

        for invalid in ({"commercial_database_bytes": 131071}, {"manufacturing_bytes": -1},
                        {"temporary_cleanup_interval_seconds": 0}, {"temporary_cleanup_interval_seconds": 10**12},
                        {"storage_path": "/private"}):
            with self.assertRaises(ValidationError):
                Configuration.model_validate({**raw, "storage": {"schema_version": 1, "preferences": {**PREFERENCES, **invalid}}})
