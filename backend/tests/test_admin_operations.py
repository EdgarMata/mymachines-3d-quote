"""Protected reporting, private aggregates and deploy-controlled preferences."""

import json
import os
from pathlib import Path
import secrets
import tempfile
import time
import unittest
from dataclasses import replace
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.admin_operations import commercial_status
from app.admin_routes import AdminDenied, admin_router, denied_response
from app.services.admin_auth import AdminSettings, AdminStore
from app.services.campaign_attribution import campaign_available, campaign_catalog
from app.services.commercial_analytics import AnalyticsStore, available
from app.services.commercial_features import CommercialFeatures, load_commercial_features
from app.services.configuration_models import Configuration
from app.services.configuration_store import ConfigurationStore, export_digest
from app.services.estimate_inputs import canonical_json, digest
from app.services.estimate_store import EstimateStore
from app.services.lead_requests import public_options
from test_configuration_management import example

ORIGIN = "http://127.0.0.1:5187"
PREFERENCES = {
    "measurement": False, "campaign_attribution": True,
    "campaigns": [{"utm_source": "synthetic", "utm_campaign": "preview", "utm_content": "sample"}],
    "retention_seconds": 60, "database_bytes": 128 * 1024,
}


class OperationsTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.now = int(time.time())
        self.features = CommercialFeatures(
            storage_dir=self.root / "commercial", analytics_storage_dir=self.root / "analytics",
            analytics=True, campaign_attribution=True, analytics_retention_seconds=120,
            campaign_catalog=campaign_catalog(json.dumps(PREFERENCES["campaigns"])),
        )
        self.admin = AdminSettings(self.root / "admin", ORIGIN, False)
        self.auth = AdminStore(self.admin.directory)
        self.password = secrets.token_urlsafe(27)
        self.auth.provision(self.password)

    def client(self, *, environment="development", configuration=None):
        app = FastAPI()
        app.add_exception_handler(AdminDenied, denied_response)
        app.include_router(admin_router(self.admin, lambda: public_options(self.features, readonly=True),
                                        store=self.auth, configuration=configuration,
                                        operational_features=lambda: self.features, environment=environment))
        client = TestClient(app, base_url=ORIGIN)
        self.addCleanup(client.close)
        return client

    def sign_in(self, client):
        result = client.post("/admin/login", headers={"Origin": ORIGIN}, json={"password": self.password})
        self.assertEqual(result.status_code, 200)
        return {"Origin": ORIGIN, "X-Admin-CSRF": result.json()["csrf_token"]}

    def report(self, client, **more):
        params = {"from": self.now - 200, "to": self.now + 20, "by_campaign": "true", **more}
        return client.get("/admin/analytics/report", params=params)

    def test_reads_require_session_and_missing_stores_are_not_initialized(self):
        client = self.client()
        for response in (client.get("/admin/integrations"), self.report(client)):
            self.assertEqual(response.status_code, 401)
            self.assertEqual(response.headers["cache-control"], "no-store")
        self.sign_in(client)
        self.features = replace(self.features, analytics=False)
        response = self.report(client)
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertFalse(response.json()["runtime"]["measurement"])
        self.assertEqual(response.json()["status"], "unavailable")
        self.assertIsNone(response.json()["report"])
        self.assertEqual(response.json()["application_origin"], ORIGIN)
        self.assertEqual(client.get("/admin/integrations").json()["queue_status"], "unavailable")
        self.assertFalse(self.features.analytics_storage_dir.exists())
        self.assertFalse(self.features.storage_dir.exists())
        invalid = self.report(client, **{"from": self.now - 91 * 86400})
        self.assertEqual(invalid.status_code, 422)
        self.assertEqual(invalid.headers["cache-control"], "no-store")
        self.assertEqual(client.post("/admin/integrations").status_code, 405)

    def test_report_uses_existing_counts_retention_and_inactive_collection(self):
        with patch.dict(os.environ, {"APP_ENV": "development"}):
            store = AnalyticsStore(self.features)
            store.record(("application_visit",), "synthetic-expired", now=self.now - 180)
            approved = PREFERENCES["campaigns"][0]
            store.record(("estimate_requested", "estimate_succeeded"), "synthetic-estimate", approved, now=self.now)
            store.record(("email_estimate_requested",), "synthetic-request", approved, now=self.now)
            store.record(("crm_opportunity_confirmed",), "synthetic-receipt", now=self.now)
        client = self.client()
        self.sign_in(client)
        self.features = replace(self.features, analytics=False, campaign_attribution=False, campaign_catalog=frozenset())
        frame = self.report(client).json()
        self.assertFalse(frame["runtime"]["measurement"])
        self.assertEqual(frame["status"], "ready")
        report = frame["report"]
        self.assertEqual(report["version"], 1)
        self.assertGreaterEqual(report["retained_from"], self.now - 120)
        self.assertEqual(report["counts"]["application_visit"], 0)
        self.assertEqual(report["counts"]["crm_lead_confirmed"], 0)
        self.assertEqual(report["counts"]["crm_opportunity_confirmed"], 1)
        self.assertEqual(report["ratios"]["successful_estimates_per_request"], 1)
        self.assertEqual(report["ratios"]["email_estimate_requests_per_success"], 1)
        self.assertIn("preview", {group["campaign"] for group in report["campaigns"]})
        for event, total in report["counts"].items():
            self.assertEqual(sum(group["counts"][event] for group in report["campaigns"]), total)
        self.assertNotIn("campaigns_truncated", report)
        self.assertNotIn("synthetic-estimate", json.dumps(frame))
        empty = self.report(client, to=self.now - 10).json()
        self.assertEqual(empty["status"], "empty")
        self.assertEqual(empty["report"]["counts"]["estimate_requested"], 0)
        self.assertIsNone(empty["report"]["ratios"]["successful_estimates_per_request"])
        self.assertNotIn("campaigns", self.report(client, by_campaign="false").json()["report"])

    def test_production_does_not_display_a_preview_database(self):
        with patch.dict(os.environ, {"APP_ENV": "development"}):
            store = AnalyticsStore(self.features)
            store.record(("application_visit",), "synthetic-preview", now=self.now)
        client = self.client(environment="production")
        self.sign_in(client)
        with patch.object(AnalyticsStore, "report", side_effect=AssertionError("The preview database must stay unread")):
            frame = self.report(client).json()
        self.assertEqual(frame["environment"], "production")
        self.assertEqual(frame["status"], "unavailable")
        self.assertIsNone(frame["report"])
        self.assertFalse(frame["runtime"]["measurement"])
        self.assertFalse(frame["runtime"]["campaign_attribution"])

    def test_campaign_groups_are_bounded_and_report_failure_is_distinct(self):
        with patch.dict(os.environ, {"APP_ENV": "development"}):
            store = AnalyticsStore(self.features)
            # Multiple historical catalogues can retain more groups than a single deployment.
            with store.connect(write=True) as db:
                db.executemany("INSERT INTO analytics_events VALUES (?,?,?,?,?,?)",
                               [(index.to_bytes(32, "big"), self.now, "application_visit", "synthetic", "sample", f"campaign-{index}")
                                for index in range(36)])
                db.execute("INSERT INTO analytics_events VALUES (?,?,?,?,?,?)",
                           (b"\xff" * 32, self.now, "application_visit", "sensitive@example.test", "", ""))
        client = self.client()
        self.sign_in(client)
        report = self.report(client).json()["report"]
        self.assertEqual(report["counts"]["application_visit"], 37)
        self.assertLessEqual(len(report["campaigns"]), 32)
        self.assertTrue(report["campaigns_truncated"])
        self.assertNotIn("sensitive@", json.dumps(report))
        with patch.dict(os.environ, {"APP_ENV": "development"}), store.connect(write=True) as db:
            db.execute("DELETE FROM analytics_events WHERE campaign NOT IN ('campaign-0', '')")
        report = self.report(client).json()["report"]
        self.assertEqual(report["counts"]["application_visit"], 2)
        self.assertEqual(len(report["campaigns"]), 1)
        self.assertEqual(report["campaigns"][0]["counts"]["application_visit"], 1)
        self.assertTrue(report["campaigns_truncated"])
        self.assertNotIn("sensitive@", json.dumps(report))
        with patch.dict(os.environ, {"APP_ENV": "development"}), store.connect(write=True) as db:
            db.execute("DROP TABLE analytics_events")
        result = self.report(client).json()
        self.assertEqual(result["status"], "failed")
        self.assertIsNone(result["report"])

    def test_delivery_aggregates_distinguish_held_accepted_and_stale_evidence(self):
        store = EstimateStore(self.features)
        with store.connect() as db:
            db.execute("BEGIN")
            db.execute("INSERT INTO configuration_revisions VALUES (?,?)", ("synthetic-revision", "synthetic-digest"))
            layout = [
                ("odoo", "awaiting_integration", None, None, None, None),
                ("odoo", "leased", "synthetic-prepared", self.now + 60, None, None),
                ("odoo", "delivered", "synthetic-prepared", None, None, self.now - 2 * 86400),
                ("odoo", "retry", "synthetic-prepared", None, "rpc_timeout", self.now),
                ("email", "awaiting_integration", None, None, None, None),
                ("email", "awaiting_integration", "synthetic-prepared", None, None, self.now),
                ("email", "suppressed", None, None, None, self.now),
                ("email_internal", "delivered", "synthetic-prepared", None, None, self.now),
                ("email_internal", "manual_review", "synthetic-prepared", None, "private relay diagnostic", self.now),
                ("email_internal", "permanent_failure", "synthetic-prepared", None, "authorization", self.now),
            ]
            for index, (target, status, prepared, lease, failure, updated) in enumerate(layout):
                identifier = f"synthetic-private-request-{index}"
                db.execute("INSERT INTO lead_requests VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", (
                    identifier, identifier, "manufacturing_quote", "synthetic@customer.test", identifier, identifier,
                    self.now, self.now + 3600, "synthetic-revision", None, "{}", "{}",
                ))
                db.execute("INSERT INTO delivery_events(id,request_id,target,status,prepared_payload,destination,"
                           "lease_until,next_attempt_at,failure_code,receipt,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)", (
                    identifier, identifier, target, status, prepared, "synthetic-private-fingerprint" if prepared else None,
                    lease, self.now + 60, failure, '{"private_receipt":"opaque"}' if status == "delivered" else None, updated,
                ))
            db.commit()

        client = self.client()
        self.sign_in(client)
        with patch("app.admin_operations.time") as clock:
            clock.time.return_value = self.now
            response = client.get("/admin/integrations")
        self.assertEqual(response.headers["cache-control"], "no-store")
        result = response.json()
        self.assertEqual(result["worker"], "unknown")
        crm, customer, internal = (result["queues"][target] for target in ("odoo", "email", "email_internal"))
        self.assertEqual(crm["counts"]["pending"], 1)
        self.assertEqual(crm["counts"]["active_lease"], 1)
        self.assertEqual(crm["evidence"], "stale")
        self.assertEqual(crm["next_retry_at"], self.now + 60)
        self.assertEqual(crm["failure_categories"], {"rpc_timeout": 1})
        self.assertEqual(customer["counts"]["held"], 1)
        self.assertEqual(customer["counts"]["pending"], 1)
        self.assertEqual(customer["counts"]["suppressed"], 1)
        self.assertEqual(internal["counts"]["delivered"], 1)
        self.assertEqual(internal["counts"]["manual_review"], 1)
        self.assertEqual(internal["counts"]["permanent_failure"], 1)
        self.assertEqual(internal["evidence"], "recent")
        self.assertEqual(internal["failure_categories"], {"authorization": 1, "other": 1})
        for secret in ("synthetic-private", "synthetic@", "private_receipt", "private relay diagnostic", str(self.root)):
            self.assertNotIn(secret, response.text)

    def test_preferences_preserve_legacy_digest_shared_draft_and_production_gates(self):
        raw = example()
        config = Configuration.model_validate(raw)
        store = ConfigurationStore(self.root / "configuration")
        revision = store.bootstrap(config)
        portable = store.export(revision.id)
        legacy_document = config.model_dump(mode="json", exclude_none=True)
        self.assertEqual(legacy_document["analytics"], {"schema_version": 1})
        digest_input = {"format_version": 1, "configuration": legacy_document, "profile_hashes": portable.profile_hashes}
        self.assertEqual(revision.digest, digest(canonical_json(digest_input).encode()))
        self.assertEqual(revision.digest, export_digest(config, portable.profile_hashes))
        client = self.client(configuration=store)
        headers = self.sign_in(client)
        path = "/admin/configuration"
        draft = client.post(path + "/draft", json={"active_id": revision.id}, headers=headers).json()
        raw["analytics"]["preferences"] = PREFERENCES
        payload = {"token": draft["token"], "configuration": raw, "structured": True}
        self.assertEqual(client.put(path + "/draft", json=payload, headers={"Origin": ORIGIN}).status_code, 403)
        self.assertEqual(client.put(path + "/draft", json=payload,
                                    headers={**headers, "Origin": "https://other.example.test"}).status_code, 403)
        saved = client.put(path + "/draft", json=payload, headers=headers)
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertEqual(saved.json()["configuration"]["pricing"], draft["configuration"]["pricing"])
        self.assertIsNone(store.export().configuration.analytics.preferences)
        valid = client.post(path + "/validate", json={"token": saved.json()["token"]}, headers=headers).json()
        self.assertEqual(client.post(path + "/activate", json={"token": valid["token"]}, headers=headers).status_code, 200)
        self.assertFalse(store.export().configuration.analytics.preferences.measurement)
        self.assertTrue(store.export().configuration.analytics.preferences.campaign_attribution)
        self.assertEqual(store.export(revision.id), portable)

        for fields in ({"campaigns": PREFERENCES["campaigns"] * 2}, {"campaigns": [{"utm_source": "name@test"}]},
                       {"retention_seconds": 59}, {"database_bytes": 64 * 1024 * 1024 + 1}, {"credentials": "unsupported"}):
            with self.assertRaises(ValidationError):
                Configuration.model_validate({**raw, "analytics": {"schema_version": 1, "preferences": {**PREFERENCES, **fields}}})
        with patch.dict(os.environ, {"APP_ENV": "production", "COMMERCIAL_ANALYTICS_ENABLED": "true",
                                     "COMMERCIAL_CAMPAIGN_ATTRIBUTION_ENABLED": "true",
                                     "COMMERCIAL_ANALYTICS_STORAGE_DIR": str(self.features.analytics_storage_dir)}):
            deployed = load_commercial_features()
            self.assertFalse(available(deployed))
            self.assertFalse(campaign_available(deployed))
            options = commercial_status(replace(self.features, requests=True, lead_capture=True), "production", self.now)["features"]
            self.assertTrue(all(not options[key]["effective"] for key in
                                ("email_estimate", "manufacturing_quote", "analytics", "campaign_attribution", "marketing")))
