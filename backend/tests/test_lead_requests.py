"""Synthetic local preview: authoritative capture without any remote delivery."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import hashlib
import json
import os
import sqlite3
import time
import unittest
from unittest.mock import patch

from fastapi import HTTPException
import trimesh
import app.main as main
from app.services.estimate_store import EstimateStore
from app.services.lead_requests import create_lead, parse_lead, privacy_version
from app.services.processing import processing_capacity
from app.services.upload_validation import MAX_UPLOAD_SIZE_BYTES
from test_estimate_snapshots import SnapshotCase
from test_processing import STL, scope_for


EMAIL = "/commercial/requests/email-estimate"
MANUFACTURING = "/commercial/requests/manufacturing-quote"


class TestLeadRequests(SnapshotCase):
    def setUp(self):
        super().setUp()
        self.settings = replace(self.settings, requests=True)
        self.store = EstimateStore(self.settings)
        patcher = patch.object(main, "commercial_features", self.settings)
        patcher.start()
        self.addCleanup(patcher.stop)
        with patch.object(main, "slice_stl", side_effect=self.mock_slice):
            self.authorization = self.post().json()["commercial"]
        self.data = {"estimate_reference": self.authorization["estimate_reference"],
                     "email": "synthetic@example.com", "full_name": "Synthetic Person",
                     "privacy_notice_version": privacy_version(self.settings), "privacy_acknowledged": True,
                     "marketing_consent": False}
        self.headers = {"Authorization": "Bearer " + self.authorization["authorization_token"],
                        "Idempotency-Key": "synthetic-key-0001"}

    def email(self, data=None, headers=None):
        return self.client.post(EMAIL, json=self.data if data is None else data,
                                headers=self.headers if headers is None else headers)

    def manufacturing(self, contents=STL, data=None, headers=None, filename="customer.stl"):
        return self.client.post(MANUFACTURING, data={"metadata": json.dumps(self.data if data is None else data)},
            files={"file": (filename, contents, "model/stl")}, headers=self.headers if headers is None else headers)

    def counts(self):
        with self.store.connect() as connection:
            return tuple(connection.execute("SELECT COUNT(*) FROM " + table).fetchone()[0]
                         for table in ("lead_requests", "delivery_events", "manufacturing_files"))

    def test_email_records_request_and_two_blocked_events_without_file(self):
        result = self.email()
        self.assertEqual(result.status_code, 202, result.text)
        self.assertEqual(set(result.json()), {"request_reference", "status", "message"})
        self.assertEqual(result.json()["status"], "recorded")
        self.assertEqual(result.headers["cache-control"], "no-store")
        self.assertEqual(self.counts(), (1, 2, 0))
        with self.store.connect() as connection:
            contact, snapshot = connection.execute("SELECT contact_json,snapshot_json FROM lead_requests").fetchone()
            events = connection.execute("SELECT target,status,attempts FROM delivery_events ORDER BY target").fetchall()
        self.assertFalse(json.loads(contact)["marketing_consent"])
        self.assertEqual(json.loads(contact)["privacy_notice_version"], privacy_version(self.settings))
        self.assertIn("privacy_recorded_at", json.loads(contact))
        self.assertEqual(json.loads(snapshot)["estimate"]["quantity"], 2)
        self.assertEqual(events, [("email", "awaiting_integration", 0), ("odoo", "awaiting_integration", 0)])
        self.assertNotIn(self.authorization["authorization_token"], contact + snapshot + result.text)
        self.assertNotIn("synthetic@example.com", result.text)

    def test_manufacturing_keeps_exact_private_blob_and_distinct_intent(self):
        email = self.email()
        headers = {**self.headers, "Idempotency-Key": "synthetic-key-0002"}
        response = self.manufacturing(headers=headers, filename="../../outside.stl")
        self.assertEqual(response.status_code, 202, response.text)
        self.assertNotEqual(email.json()["request_reference"], response.json()["request_reference"])
        self.assertEqual(self.counts(), (2, 4, 1))
        with self.store.connect() as connection:
            blob, size, expiry = connection.execute("SELECT contents,size_bytes,expires_at FROM manufacturing_files").fetchone()
            promoted, snapshot = connection.execute(
                "SELECT promotes_request_id,snapshot_json FROM lead_requests WHERE kind='manufacturing_quote'",
            ).fetchone()
        self.assertEqual(blob, STL)
        self.assertEqual(size, len(STL))
        self.assertGreaterEqual(expiry, int(time.time()) + 90 * 86400 - 3)
        self.assertEqual(promoted, email.json()["request_reference"])
        self.assertEqual(json.loads(snapshot)["original_stl"]["filename"], "outside.stl")
        self.assertFalse((self.root.parent / "outside.stl").exists())

    def test_email_name_optional_manufacturing_name_required(self):
        optional = {key: value for key, value in self.data.items() if key != "full_name"}
        self.assertEqual(self.email(data=optional).status_code, 202)
        self.assertEqual(self.manufacturing(data=optional).status_code, 422)
        self.assertEqual(self.manufacturing(data={**self.data, "full_name": "   "}).status_code, 422)

    def test_invalid_missing_duplicate_and_expired_authorization(self):
        for headers in ({}, {**self.headers, "Authorization": "Bearer " + "x" * 43},
                        {**self.headers, "Authorization": "Bearer " + self.authorization["estimate_reference"]}):
            self.assertEqual(self.email(headers=headers).status_code, 403)
        with self.store.connect() as connection:
            connection.execute("UPDATE estimate_snapshots SET expires_at=0")
        self.assertEqual(self.email().status_code, 403)
        self.assertEqual(self.manufacturing().status_code, 403)
        self.assertEqual(self.counts(), (0, 0, 0))

    def test_duplicate_keys_and_natural_duplicates_share_receipt_and_events(self):
        first = self.email().json()
        self.assertEqual(self.email().json(), first)
        other = {**self.headers, "Idempotency-Key": "synthetic-key-0002"}
        self.assertEqual(self.email(headers=other).json(), first)
        self.assertEqual(self.email(data={**self.data, "marketing_consent": True}, headers=other).status_code, 409)
        self.assertEqual(self.manufacturing(headers=other).status_code, 409)
        self.assertEqual(self.counts(), (1, 2, 0))

    def test_manufacturing_duplicates_do_not_duplicate_file(self):
        first = self.manufacturing()
        self.assertEqual(first.status_code, 202)
        self.assertEqual(self.manufacturing(filename="renamed.stl").json(), first.json())
        self.assertEqual(self.counts(), (1, 2, 1))

    def test_changed_file_size_or_contents_is_rejected(self):
        for contents in (STL + b"x", bytes([STL[0] ^ 1]) + STL[1:]):
            self.assertEqual(self.manufacturing(contents=contents).status_code, 422)
        self.assertEqual(self.manufacturing(filename="model.exe").status_code, 400)
        self.assertEqual(self.counts(), (0, 0, 0))

    def test_client_prices_statistics_and_unknown_fields_are_rejected(self):
        for field in ("selling_price_eur", "pricing", "slicing", "tax_id", "authorization_token"):
            self.assertEqual(self.email(data={**self.data, field: "untrusted"}).status_code, 422)
        self.assertEqual(self.client.post(EMAIL + "?price=0.01", json=self.data, headers=self.headers).status_code, 422)
        self.assertEqual(self.counts(), (0, 0, 0))

    def test_privacy_version_acknowledgement_and_separate_marketing_consent(self):
        for changed in ({"privacy_notice_version": "old"}, {"privacy_acknowledged": False},
                        {"marketing_consent": "true"}, {"privacy_acknowledged": 1}):
            self.assertIn(self.email(data={**self.data, **changed}).status_code, (409, 422))
        self.assertEqual(self.email(data={**self.data, "marketing_consent": True}).status_code, 202)
        with self.store.connect() as connection:
            contact = json.loads(connection.execute("SELECT contact_json FROM lead_requests").fetchone()[0])
        self.assertTrue(contact["marketing_consent"])
        self.assertEqual(self.counts(), (1, 2, 0))  # No marketing delivery event.

    def test_bounded_email_text_and_attribution_validation(self):
        for value in ("bad", "a\r\nBcc: other@example.com", ".a@example.com", "a..b@example.com", "a@-invalid.com"):
            self.assertEqual(self.email(data={**self.data, "email": value}).status_code, 422)
        self.assertEqual(self.manufacturing(data={**self.data, "additional_requirements": "x" * 2001}).status_code, 422)
        self.assertEqual(self.manufacturing(data={**self.data, "phone": "123\n456"}).status_code, 422)
        self.assertEqual(self.email(data={**self.data, "attribution": {"utm_source": "synthetic"}}).status_code, 422)
        enabled = replace(self.settings, campaign_attribution=True)
        with patch.object(main, "commercial_features", enabled):
            self.assertEqual(self.email(data={**self.data, "attribution": {"utm_source": "x" * 129}}).status_code, 422)
            self.assertEqual(self.email(data={**self.data, "attribution": {"arbitrary_url": "invalid"}}).status_code, 422)
            self.assertEqual(self.email(data={**self.data, "attribution": {"utm_source": "synthetic"}}).status_code, 202)

    def test_capacity_limits_and_failure_leave_estimation_operational(self):
        with patch.object(main, "commercial_features", replace(self.settings, max_manufacturing_bytes=len(STL)-1)):
            self.assertEqual(self.manufacturing().status_code, 413)
        with patch("app.services.lead_requests.capacity", return_value=(self.settings.max_requests, 0)):
            self.assertEqual(self.email().status_code, 503)
        for error in (sqlite3.OperationalError("SECRET /private/db"), PermissionError("SECRET")):
            with patch.object(main, "create_lead", side_effect=error), self.assertLogs("app.services.estimate_store") as logs:
                response = self.email()
            self.assertEqual(response.status_code, 503)
            self.assertNotIn("SECRET", response.text + str(logs.output))
        self.assertEqual(self.counts(), (0, 0, 0))
        with patch.object(main, "slice_stl", side_effect=self.mock_slice):
            self.assertEqual(self.post().json()["status"], "estimated")

    def test_maximum_stl_fits_default_storage_and_full_database_rolls_back(self):
        # A small solid padded with valid blank ASCII STL lines reaches the
        # byte boundary while remaining under the triangle limit.
        stl = trimesh.creation.box(extents=[10, 20, 30]).export(file_type="stl_ascii").encode() + b"\n"
        lines, tail = divmod(MAX_UPLOAD_SIZE_BYTES - len(stl), 1024)
        stl += (b" " * 1023 + b"\n") * lines + b" " * tail
        self.assertEqual(len(stl), 50 * 1024 * 1024)
        with patch.object(main, "slice_stl", side_effect=self.mock_slice):
            quote = self.client.post("/estimate", files={"file": ("synthetic.stl", stl, "model/stl")})
        self.assertEqual(quote.status_code, 200, quote.text)
        authorization = quote.json()["commercial"]
        data = {**self.data, "estimate_reference": authorization["estimate_reference"]}
        headers = {**self.headers, "Authorization": "Bearer " + authorization["authorization_token"]}
        accepted = self.manufacturing(stl, data, headers)
        self.assertEqual(accepted.status_code, 202, accepted.text)
        self.assertEqual(self.counts(), (1, 2, 1))

        # 64 MiB can hold one 50 MiB BLOB but a second insert must hit SQLite's
        # main-file limit. Exercise real rollback rather than mocking failure.
        capped = replace(self.settings, max_database_bytes=64 * 1024 * 1024)
        with patch.object(main, "commercial_features", capped), self.assertLogs("app.services.estimate_store"):
            rejected = self.manufacturing(stl, {**data, "email": "second@example.test"},
                                          {**headers, "Idempotency-Key": "synthetic-key-0002"})
        self.assertEqual(rejected.status_code, 503, rejected.text)
        self.assertEqual(self.counts(), (1, 2, 1))
        with self.store.connect(readonly=True) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM request_idempotency").fetchone()[0], 1)
            rowid, size = db.execute("SELECT rowid,size_bytes FROM manufacturing_files").fetchone()
            self.assertEqual(size, len(stl))
            checksum = hashlib.sha256()
            with db.blobopen("manufacturing_files", "contents", rowid, readonly=True) as blob:
                while chunk := blob.read(1024 * 1024):
                    checksum.update(chunk)
            self.assertEqual(checksum.digest(), hashlib.sha256(stl).digest())

    def test_legacy_capacity_disables_new_manufacturing_without_disabling_email(self):
        limited = replace(self.settings, max_database_bytes=64 * 1024 * 1024, max_manufacturing_bytes=32 * 1024 * 1024)
        with patch.object(main, "commercial_features", limited):
            options = self.client.get("/commercial/options").json()
            self.assertTrue(options["email_estimate"])
            self.assertFalse(options["manufacturing_quote"])
            self.assertEqual(self.manufacturing().status_code, 503)
            self.assertEqual(self.email().status_code, 202)
            with patch.object(main, "slice_stl", side_effect=self.mock_slice):
                self.assertEqual(self.post().json()["status"], "estimated")
        self.assertEqual(self.counts(), (1, 2, 0))

    def test_event_failure_rolls_back_contact_blob_and_idempotency(self):
        with self.store.connect() as connection:
            connection.execute("CREATE TRIGGER reject_event BEFORE INSERT ON delivery_events BEGIN SELECT RAISE(ABORT,'synthetic failure'); END")
        with self.assertLogs("app.services.estimate_store"):
            self.assertEqual(self.manufacturing().status_code, 503)
        self.assertEqual(self.counts(), (0, 0, 0))
        with self.store.connect() as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM request_idempotency").fetchone()[0], 0)
            connection.execute("DROP TRIGGER reject_event")
        self.assertEqual(self.manufacturing().status_code, 202)

    def test_retention_pins_unresolved_delivery_until_success_then_cascades(self):
        response = self.manufacturing()
        self.assertEqual(response.status_code, 202)
        now = int(time.time())
        self.store.cleanup(now=now + 86401)
        self.assertEqual(self.count(), 0)
        self.assertEqual(self.counts(), (1, 2, 1))
        with self.store.connect() as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM configuration_revisions").fetchone()[0], 1)
        self.store.cleanup(now=now + 90 * 86400 + 1)
        self.assertEqual(self.counts(), (1, 2, 1))
        with self.store.connect() as connection:
            connection.execute("UPDATE delivery_events SET status='delivered' WHERE target='odoo'")
        self.store.cleanup(now=now + 90 * 86400 + 2)
        self.assertEqual(self.counts(), (0, 0, 0))
        with self.store.connect() as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM request_idempotency").fetchone()[0], 0)

    def test_file_can_expire_before_contact_and_cleanup_is_bounded(self):
        settings = replace(self.settings, manufacturing_retention_seconds=1, cleanup_batch_size=1)
        with patch.object(main, "commercial_features", settings):
            self.assertEqual(self.manufacturing(data={**self.data, "privacy_notice_version": privacy_version(settings)}).status_code, 202)
        with self.store.connect() as connection:
            connection.execute("UPDATE delivery_events SET status='delivered' WHERE target='odoo'")
        self.store.cleanup(now=int(time.time()) + 2)
        self.assertEqual(self.counts(), (1, 2, 0))

    def test_capabilities_are_local_only_fail_closed_and_never_activated_by_provider_flags(self):
        response = self.client.get("/commercial/options").json()
        self.assertTrue(response["email_estimate"] and response["manufacturing_quote"])
        self.assertTrue(response["development_preview"])
        with patch.dict(os.environ, {"APP_ENV": "production"}), patch.object(main, "commercial_features", replace(self.settings, odoo=True, email=True)):
            self.assertFalse(self.client.get("/commercial/options").json()["email_estimate"])
            self.assertEqual(self.email().status_code, 404)
        with patch("app.services.lead_requests.capacity", side_effect=PermissionError("private")):
            self.assertFalse(self.client.get("/commercial/options").json()["email_estimate"])

    def test_busy_rejection_happens_before_upload_body_and_streaming_json_is_bounded(self):
        async def call(body, headers=None):
            messages = []
            scope = scope_for(EMAIL)
            scope["headers"] = [(k.lower().encode(), v.encode()) for k, v in self.headers.items()]
            scope["headers"] += [(b"content-type", b"application/json")] + (headers or [])
            async def receive():
                if body is None:
                    raise AssertionError("Rejected request consumed body")
                return {"type": "http.request", "body": body, "more_body": False}
            async def send(message):
                messages.append(message)
            await main.app(scope, receive, send)
            return messages[0]["status"]
        lease = processing_capacity.admit()
        try:
            self.assertEqual(asyncio.run(call(None)), 503)
        finally:
            lease.finish_request()
        self.assertEqual(asyncio.run(call(b"x" * 16385)), 413)
        self.assertEqual(asyncio.run(call(None, [(b"content-length", b"16385")])), 413)

    def test_v1_migration_preserves_existing_authorization(self):
        with self.store.connect() as connection:
            for table in ("request_idempotency", "delivery_events", "manufacturing_files", "lead_requests"):
                connection.execute("DROP TABLE " + table)
            connection.execute("PRAGMA user_version=1")
        self.assertIsNotNone(self.store.authorize(self.authorization["estimate_reference"], self.authorization["authorization_token"]))
        self.assertEqual(self.email().status_code, 202)

    def test_duplicate_json_and_multiple_multipart_fields_are_rejected(self):
        raw = json.dumps(self.data).replace('"marketing_consent": false', '"marketing_consent": false,"marketing_consent": true')
        self.assertEqual(self.client.post(EMAIL, content=raw, headers={**self.headers, "Content-Type": "application/json"}).status_code, 422)
        self.assertEqual(self.client.post(MANUFACTURING, files=[("file", ("a.stl", STL)), ("file", ("b.stl", STL))],
                                         data={"metadata": json.dumps(self.data)}, headers=self.headers).status_code, 400)

    def test_concurrent_replays_create_one_request_and_event_pair(self):
        data = parse_lead(json.dumps(self.data), "email_estimate")
        def capture(_):
            try:
                return create_lead(self.settings, "email_estimate", data,
                                   self.authorization["authorization_token"], "synthetic-key-0001")
            except sqlite3.OperationalError as error:
                self.assertIn("locked", str(error))
                return None  # The 100ms lock budget deliberately fails fast.
        with ThreadPoolExecutor(max_workers=2) as pool:
            receipts = [item for item in pool.map(capture, range(2)) if item is not None]
        self.assertGreater(len(receipts), 0)
        self.assertEqual(len({item["request_reference"] for item in receipts}), 1)
        self.assertEqual(self.counts(), (1, 2, 0))

    def test_expired_request_is_not_reported_as_a_live_success(self):
        self.assertEqual(self.email().status_code, 202)
        with self.store.connect() as connection:
            connection.execute("UPDATE lead_requests SET expires_at=0")
        self.assertEqual(self.email().status_code, 409)

    def test_expiration_sweep_deletes_at_most_one_request_batch(self):
        for index in range(3):
            data = {**self.data, "email": f"synthetic{index}@example.com"}
            self.assertEqual(self.email(data=data, headers={**self.headers, "Idempotency-Key": f"synthetic-key-{index:04}"}).status_code, 202)
        with self.store.connect() as connection:
            connection.execute(
                "UPDATE delivery_events SET status='delivered' WHERE id IN ("
                "SELECT id FROM delivery_events WHERE target='odoo' ORDER BY id LIMIT 2)"
            )
        store = EstimateStore(replace(self.settings, cleanup_batch_size=1))
        now = int(time.time()) + 90 * 86400 + 1
        store.cleanup(now=now)
        self.assertEqual(self.counts(), (2, 4, 0))
        store.cleanup(now=now)
        store.cleanup(now=now)
        self.assertEqual(self.counts(), (1, 2, 0))

    def test_duplicate_authorization_headers_cannot_authorize(self):
        headers = [("Authorization", self.headers["Authorization"]),
                   ("Authorization", self.headers["Authorization"]), ("Idempotency-Key", "synthetic-key-0001")]
        self.assertEqual(self.email(headers=headers).status_code, 403)

    def test_retention_change_requires_a_new_privacy_acknowledgement(self):
        changed = replace(self.settings, request_retention_seconds=self.settings.request_retention_seconds + 86400)
        with patch.object(main, "commercial_features", changed):
            notice = self.client.get("/commercial/options").json()["privacy_notice"]
            self.assertNotEqual(notice["version"], self.data["privacy_notice_version"])
            obsolete = self.email()
            self.assertEqual(obsolete.status_code, 409)
            self.assertIn("current privacy notice", obsolete.json()["detail"])
            self.assertEqual(self.email(data={**self.data, "privacy_notice_version": notice["version"]}).status_code, 202)


class TestLeadConfiguration(unittest.TestCase):
    def test_request_switch_requires_capture_and_retention_relationship(self):
        from app.services.commercial_features import load_commercial_features
        for env in ({"COMMERCIAL_REQUESTS_ENABLED": "true", "COMMERCIAL_LEAD_CAPTURE_ENABLED": "false"},
                    {"COMMERCIAL_MANUFACTURING_RETENTION_SECONDS": "7776001"},
                    {"COMMERCIAL_REQUEST_RETENTION_SECONDS": "1", "COMMERCIAL_MANUFACTURING_RETENTION_SECONDS": "1"}):
            with patch.dict(os.environ, env), self.assertRaises(ValueError):
                load_commercial_features()
