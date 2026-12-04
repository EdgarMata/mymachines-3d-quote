"""Synthetic preview, durable conversion identity, privacy and bounded storage."""

from dataclasses import replace
import json
from pathlib import Path
import sqlite3
import tempfile
import time
import unittest
from unittest.mock import patch
import uuid

import app.main as main
from app.commercial_worker import DeliveryWorker, WorkerLimits
from app.services.campaign_attribution import campaign_catalog
from app.services.commercial_analytics import AnalyticsStore
from app.services.commercial_features import CommercialFeatures, load_commercial_features
from app.services.delivery_outbox import DeliveryOutbox
from app.services.email_delivery import EmailDestination, EmailOutbox
from app.services.estimate_store import EstimateStore
from app.services.odoo_delivery import RpcFailure
from test_commercial_delivery import DESTINATION
from test_estimate_snapshots import SnapshotCase
from test_processing import STL
from app.services.lead_requests import privacy_version


CAMPAIGN = {"utm_source": "synthetic", "utm_medium": "demo", "utm_campaign": "preview", "utm_term": "private-tag"}
CATALOG = campaign_catalog(json.dumps([CAMPAIGN]))


def headers(campaign=CAMPAIGN):
    return {"X-Quote-Measurement": str(uuid.uuid4()), "X-Quote-Campaign": json.dumps(campaign)}


class TestAnalyticsAPI(SnapshotCase):
    def setUp(self):
        super().setUp()
        self.settings = replace(self.settings, requests=True, analytics=True, campaign_attribution=True,
                                campaign_catalog=CATALOG, analytics_storage_dir=self.root / "analytics")
        self.preview = patch.object(main, "commercial_features", self.settings)
        self.preview.start()
        self.addCleanup(self.preview.stop)
        self.analytics = AnalyticsStore(self.settings)

    def estimate(self, header=None):
        with patch.object(main, "slice_stl", side_effect=self.mock_slice):
            return self.client.post("/estimate", files={"file": ("private.stl", STL)}, headers=header or {})

    def submit(self, authorization, *, manufacturing=False, extra_headers=None, **extra):
        contact = {"estimate_reference": authorization["estimate_reference"], "email": "private@example.test",
                   "full_name": "Private Name", "privacy_acknowledged": True,
                   "privacy_notice_version": privacy_version(self.settings), **extra}
        request_headers = {"Authorization": f"Bearer {authorization['authorization_token']}",
                           "Idempotency-Key": "test-key-" + ("manufacturing" if manufacturing else "estimate"),
                           **(extra_headers or {})}
        if manufacturing:
            return self.client.post("/commercial/requests/manufacturing-quote", headers=request_headers,
                                    data={"metadata": json.dumps(contact)}, files={"file": ("private.stl", STL)})
        return self.client.post("/commercial/requests/email-estimate", json=contact, headers=request_headers)

    def report(self):
        return self.analytics.report(0, int(time.time()) + 2, by_campaign=True)

    def test_default_and_production_do_not_collect(self):
        self.assertFalse(load_commercial_features().analytics)
        route = "/commercial/analytics/application_visit"
        self.assertEqual(self.client.post(route).status_code, 404)
        self.assertEqual(self.estimate().status_code, 200)
        with patch.dict("os.environ", {"APP_ENV": "production"}):
            self.assertFalse(self.client.get("/commercial/options").json()["analytics"])
            self.assertFalse(self.client.get("/commercial/options").json()["campaign_attribution"])
            self.assertEqual(self.client.post(route, headers=headers()).status_code, 404)
            self.assertEqual(self.estimate(headers()).status_code, 200)
        self.assertFalse(self.settings.analytics_storage_dir.exists())

    def test_opt_in_vocabulary_and_approved_campaign(self):
        visit = "/commercial/analytics/application_visit"
        operation = headers()
        self.assertEqual(self.client.post(visit, headers=operation).status_code, 204)
        self.assertEqual(self.client.post(visit, headers=operation).status_code, 204)
        self.assertEqual(self.client.post("/commercial/analytics/model_upload_started",
                                         headers=headers({"utm_source": "private@example.test"})).status_code, 204)
        self.assertEqual(self.client.post("/commercial/analytics/crm_lead_confirmed", headers=headers()).status_code, 404)
        self.assertEqual(self.client.get(visit).status_code, 405)
        self.assertEqual(self.client.post(visit, headers=headers(), json={"price": 1}).status_code, 400)
        self.assertEqual(self.client.post(visit, headers=headers(), params={"utm_source": "private"}).status_code, 400)
        self.assertEqual(self.client.post(visit, headers=headers({"utm_source": "x" * 700})).status_code, 204)
        with patch.object(main, "_analyze_model", return_value={"filename": "private.stl",
                "status": "ready", "orientation": self.estimate().json()["orientation"],
                "machine_selection": self.estimate().json()["machine_selection"],
                "display_machine": {"id": "test", "label": "Printer",
                                    "build_volume_mm": {"x": 100, "y": 100, "z": 100}, "quoting_enabled": True}}):
            self.assertEqual(self.client.post("/analyze", files={"file": ("private.stl", STL)},
                                              headers=headers()).status_code, 200)
        self.assertEqual(self.estimate(headers()).status_code, 200)
        with patch.object(main, "_estimate_model", return_value={**self.estimate().json(),
                "status": "technical_review_required", "message": "Review", "slicing": None, "pricing": None}):
            self.assertEqual(self.estimate(headers()).status_code, 200)
        self.assertEqual(self.client.post("/estimate", params={"quantity": 0}, headers=headers(),
                                          files={"file": ("private.stl", STL)}).status_code, 400)
        report = self.report()
        self.assertEqual(report["counts"]["application_visit"], 2)
        self.assertEqual(report["counts"]["analysis_completed"], 1)
        self.assertEqual(report["counts"]["model_upload_started"], 1)
        self.assertEqual(report["counts"]["estimate_requested"], 3)
        self.assertEqual(report["counts"]["estimate_succeeded"], 1)
        self.assertEqual(report["counts"]["estimate_failed"], 1)
        self.assertEqual(report["counts"]["estimate_manual_review"], 1)
        self.assertEqual(report["ratios"]["successful_estimates_per_request"], 1/3)
        self.assertNotIn("private", json.dumps(report))

    def test_attribution_bound_to_estimate_and_request_independent_of_analytics(self):
        attribution_only = replace(self.settings, analytics=False)
        campaign_header = {"X-Quote-Campaign": json.dumps(CAMPAIGN)}
        with patch.object(main, "commercial_features", attribution_only):
            self.assertTrue(self.client.get("/commercial/options").json()["campaign_attribution"])
            authorization = self.estimate(campaign_header).json()["commercial"]
            response = self.submit(authorization, extra_headers=campaign_header,
                                   attribution={"utm_source": "client-forged"})
            self.assertEqual(response.status_code, 202)
            other = self.submit(authorization, manufacturing=True, extra_headers=headers({"utm_source": "forged"}))
            self.assertEqual(other.status_code, 202)
        with EstimateStore(self.settings).connect() as db:
            rows = db.execute("SELECT kind,contact_json FROM lead_requests").fetchall()
        self.assertEqual(json.loads(dict(rows)["email_estimate"])["attribution"], CAMPAIGN)
        self.assertIsNone(json.loads(dict(rows)["manufacturing_quote"])["attribution"])
        self.assertFalse(self.settings.analytics_storage_dir.exists())

    def test_durable_conversions_and_receipt_reconciliation(self):
        authorization = self.estimate(headers()).json()["commercial"]
        self.assertEqual(self.submit(authorization, privacy_acknowledged=False,
                                     extra_headers=headers()).status_code, 409)
        email = self.submit(authorization, extra_headers=headers())
        manufacturing = self.submit(authorization, manufacturing=True, extra_headers=headers())
        self.assertEqual((email.status_code, manufacturing.status_code), (202, 202))
        for _ in range(2):
            self.assertEqual(self.submit(authorization, extra_headers=headers()).json(), email.json())

        class CRM:
            def __init__(self):
                self.destination_receipt = None

            def send(self, payload):
                kind = "lead" if payload["kind"] == "email_estimate" else "opportunity"
                self.destination_receipt = {"status": "already_processed", "request_reference": payload["request_reference"],
                                            "crm_id": 41, "crm_type": kind}
                if kind == "opportunity":
                    raise RpcFailure("rpc_timeout")
                return {**self.destination_receipt, "status": "processed"}

            def lookup(self, reference):
                if reference != self.destination_receipt["request_reference"]:
                    raise ValueError("Unexpected reconciliation.")
                return self.destination_receipt

        class Mail:
            def send(self, payload):
                return {"status": "processed", "request_reference": payload["request_reference"], "mail_state": "outgoing"}

        now = int(time.time())
        source = EstimateStore(self.settings)
        with source.connect() as db:
            db.execute("UPDATE lead_requests SET created_at=created_at-1 WHERE kind='email_estimate'")
        crm = DeliveryOutbox(source, DESTINATION)
        worker = DeliveryWorker(crm, CRM(), WorkerLimits(), lambda: now)
        self.assertTrue(worker.step())
        self.assertTrue(worker.step())
        self.assertEqual(self.report()["counts"]["crm_opportunity_confirmed"], 0)
        now += 60
        self.assertTrue(worker.step())
        self.assertFalse(worker.step())
        with source.connect() as db:
            event, = db.execute("SELECT id FROM delivery_events WHERE target='email' AND request_id=?",
                                (manufacturing.json()["request_reference"],)).fetchone()
        destination = EmailDestination(DESTINATION, "a" * 64)
        self.assertTrue(EmailOutbox(source, destination).admit(event, now))
        for target in ("email", "email_internal"):
            outbox = EmailOutbox(source, destination, target)
            worker = DeliveryWorker(outbox, Mail(), WorkerLimits(), lambda: now)
            self.assertTrue(worker.step())
            self.assertFalse(worker.step())
        counts = self.report()["counts"]
        for key in ("email_estimate_requested", "manufacturing_quote_requested", "crm_lead_confirmed",
                    "crm_opportunity_confirmed"):
            self.assertEqual(counts[key], 1)
        self.assertEqual(counts["email_accepted_by_odoo"], 2)
        reports = json.dumps(self.report())
        with self.analytics.connect() as db:
            contents = str(db.execute("SELECT * FROM analytics_events").fetchall())
        for marker in ("Private Name", "private@example.test", "private.stl", "private-tag",
                       authorization["authorization_token"], authorization["estimate_reference"],
                       email.json()["request_reference"]):
            self.assertNotIn(marker, reports + contents)

    def test_unavailable_store_keeps_authoritative_operations_working(self):
        with patch.object(AnalyticsStore, "record", side_effect=sqlite3.OperationalError("private-path")):
            with self.assertLogs("app.services.commercial_analytics") as logs:
                estimate = self.estimate(headers())
                request = self.submit(estimate.json()["commercial"], extra_headers=headers())
        self.assertEqual((estimate.status_code, request.status_code), (200, 202))
        self.assertNotIn("private-path", str(logs.output))


class TestAnalyticsStore(unittest.TestCase):
    def test_retention_capacity_and_operator_interval(self):
        with tempfile.TemporaryDirectory() as directory:
            settings = CommercialFeatures(analytics=True, analytics_storage_dir=Path(directory),
                                          analytics_retention_seconds=100, analytics_max_database_bytes=128 * 1024)
            store = AnalyticsStore(settings)
            store.record(("application_visit",), "expired", now=10)
            store.record(("estimate_requested", "estimate_failed"), "first", now=20)
            store.record(("estimate_requested", "estimate_succeeded"), "first", now=21)
            store.record(("application_visit",), "last", now=80)
            self.assertEqual(store.report(20, 80, now=90)["counts"]["application_visit"], 0)
            self.assertEqual(store.report(20, 81, now=90)["counts"]["estimate_succeeded"], 0)
            self.assertEqual(store.prune(now=121), 3)
            self.assertEqual(store.report(0, 100, now=121)["counts"]["application_visit"], 1)
            for index in range(10000):
                try:
                    store.record(("application_visit",), f"operation:{index}", now=121)
                except sqlite3.OperationalError:
                    break
            else:
                self.fail("SQLite storage capacity was not enforced.")
            self.assertLessEqual((Path(directory) / "analytics.sqlite3").stat().st_size, 128 * 1024)
            self.assertFalse((Path(directory) / "estimates.sqlite3").exists())
            with store.connect() as db:
                self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 1)
