"""Focus on held events, independent notification outcomes, and unchanged CRM state."""

from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app.commercial_worker import DeliveryWorker, WorkerLimits, main
from app.services.commercial_features import CommercialFeatures
from app.services.delivery_outbox import DeliveryOutbox
from app.services.email_delivery import EmailDestination, EmailOutbox
from app.services.estimate_store import EstimateStore
from app.services.odoo_delivery import Destination, RpcFailure
from delivery_fixtures import add_request


class TestEmailOutbox(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.store = EstimateStore(CommercialFeatures(storage_dir=Path(temporary.name)))
        self.odoo = Destination("https://example.test", "quote", "synthetic", "private-test", "1" * 32)
        self.dest = EmailDestination(self.odoo, "2" * 64)
        self.customer = EmailOutbox(self.store, self.dest)
        self.internal = EmailOutbox(self.store, self.dest, "email_internal")
        self.now = 200

    def request(self, kind="manufacturing_quote"):
        with self.store.connect() as connection:
            return add_request(connection, kind)

    def test_gate_requires_per_event_authorization_and_suppression_is_terminal(self):
        _, crm, mail = self.request()
        self.assertIsNone(self.customer.claim(self.now, 30, 2))
        self.assertIsNone(self.internal.claim(self.now, 30, 2))
        self.assertEqual(self.customer.status(self.now)["held"], 1)
        self.assertTrue(self.customer.suppress(mail, self.now))
        self.assertFalse(self.customer.admit(mail, self.now))
        self.assertFalse(self.customer.admit(crm, self.now))
        self.assertEqual(self.customer.status(self.now)["suppressed"], 1)
        claim = DeliveryOutbox(self.store, self.odoo).claim(self.now, 30, 2)
        self.assertEqual(claim.event_id, crm)

    def test_admission_independent_delivery_and_recovery(self):
        ref, crm_id, mail = self.request()
        self.assertTrue(self.customer.admit(mail, self.now))
        self.assertFalse(self.customer.admit(mail, self.now))
        events = []
        committed = {}

        class RPC:
            def __init__(self, target):
                self.target = target

            def lookup(self, reference):
                events.append((self.target, "lookup"))
                return committed.get(self.target, {"status": "not_found"})

            def send(self, payload):
                assert payload["request_reference"] == ref
                events.append((self.target, "send"))
                queued = {"status": "processed", "request_reference": ref, "mail_state": "outgoing"}
                committed[self.target] = {**queued, "status": "already_processed"}
                if self.target == "internal":
                    raise RpcFailure("rpc_timeout")
                return queued

        limits = WorkerLimits()
        customer = DeliveryWorker(self.customer, RPC("customer"), limits, lambda: self.now)
        internal = DeliveryWorker(self.internal, RPC("internal"), limits, lambda: self.now)
        self.assertTrue(customer.step())
        self.assertTrue(internal.step())
        self.assertEqual(self.customer.status(self.now)["delivered"], 1)
        self.assertEqual(self.internal.status(self.now)["retry"], 1)
        self.now += limits.retry_cap_seconds
        restarted = DeliveryWorker(EmailOutbox(self.store, self.dest, "email_internal"), RPC("internal"), limits,
                                   lambda: self.now)
        self.assertTrue(restarted.step())
        self.assertFalse(customer.step())
        self.assertEqual(events, [("customer", "send"), ("internal", "send"), ("internal", "lookup")])
        self.assertEqual(self.internal.status(self.now)["delivered"], 1)
        output = StringIO()
        with patch.dict(os.environ, {"COMMERCIAL_STORAGE_DIR": str(self.store.settings.storage_dir)}, clear=True):
            with patch("sys.argv", ["worker", "email-status"]), redirect_stdout(output):
                self.assertEqual(main(), 0)
        for counts in json.loads(output.getvalue()).values():
            self.assertEqual(counts["accepted_by_odoo"], 1)
            self.assertNotIn("delivered", counts)
        with self.store.connect() as connection:
            self.assertEqual(connection.execute("SELECT status,attempts,prepared_payload,destination FROM "
                                                "delivery_events WHERE id=?", (crm_id,)).fetchone(),
                             ("awaiting_integration", 0, None, None))
            self.assertEqual(json.loads(connection.execute("SELECT receipt FROM delivery_events "
                "WHERE target='email_internal'").fetchone()[0])["status"], "already_processed")

    def test_pending_email_holds_source_and_route_changes_fail_closed(self):
        request, _, mail = self.request()
        self.assertTrue(self.customer.admit(mail, self.now))
        with self.store.connect() as connection:
            connection.execute("UPDATE delivery_events SET status='delivered' WHERE target='odoo'")
        self.store.cleanup(501)
        with self.store.connect() as connection:
            self.assertIsNotNone(connection.execute("SELECT 1 FROM lead_requests WHERE id=?", (request,)).fetchone())
            self.assertIsNone(connection.execute("SELECT 1 FROM manufacturing_files WHERE request_id=?",
                                                 (request,)).fetchone())
        changed = EmailOutbox(self.store, EmailDestination(self.odoo, "3" * 64))
        self.assertIsNone(changed.claim(501, 30, 2))
        self.assertFalse(changed.replay(mail, 501))
        self.assertEqual(self.customer.review()[0]["code"], "destination_changed")
        self.assertTrue(self.customer.replay(mail, 501))

    def test_crashed_mail_lease_is_fenced_and_reconciled(self):
        _, _, event = self.request("email_estimate")
        self.assertTrue(self.customer.admit(event, self.now))
        first = self.customer.claim(self.now, 30, 2)
        self.assertIsNone(self.customer.claim(220, 30, 2))
        second = self.customer.claim(230, 30, 2)
        self.assertEqual(first.payload, second.payload)
        self.assertEqual(second.attempts, 2)
        self.assertFalse(self.customer.finish(first, 231, "retry", code="rpc_timeout"))
        self.assertTrue(self.customer.finish(second, 231, "manual_review", code="retry_exhausted"))
