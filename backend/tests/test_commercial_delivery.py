import base64
import concurrent.futures
from contextlib import closing, contextmanager, redirect_stdout
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import xmlrpc.client

from app.commercial_worker import DeliveryWorker, WorkerLimits, main
from app.services.commercial_features import CommercialFeatures
from app.services.commercial_schema import migrate_leads
from app.services.delivery_outbox import DeliveryOutbox, backoff
from app.services.estimate_store import EstimateStore
from app.services.odoo_delivery import (
    CHUNK_BYTES, MAX_STL_BYTES, Destination, MAX_RESPONSE, MODEL, OdooRPC, RpcFailure, read_destination,
)
from delivery_fixtures import add_request


DESTINATION = Destination("https://odoo.example.test", "synthetic_db", "test-account", "test-key", "c" * 32)


def receipt(reference, status="processed"):
    return {"status": status, "request_reference": reference, "crm_id": 41, "crm_type": "opportunity"}


class FakeRPC:
    def __init__(self):
        self.results = {}
        self.calls = []
        self.failure = None
        self.committed_timeout = False

    def send(self, payload):
        reference = payload["request_reference"]
        self.calls.append(("send", payload))
        if self.failure:
            raise RpcFailure(self.failure)
        self.results[reference] = receipt(reference, "already_processed")
        if self.committed_timeout:
            raise RpcFailure("rpc_timeout")
        return receipt(reference)

    def lookup(self, reference):
        self.calls.append(("lookup", reference))
        return self.results.get(reference, {"status": "not_found"})


class TestOutbox(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.settings = CommercialFeatures(storage_dir=Path(directory.name))
        self.store = EstimateStore(self.settings)
        self.outbox = DeliveryOutbox(self.store, DESTINATION)
        self.now = 200
        self.rpc = FakeRPC()
        self.limits = WorkerLimits()
        self.worker = DeliveryWorker(self.outbox, self.rpc, self.limits, lambda: self.now)
        with self.store.connect() as connection:
            self.request_id, self.event_id, self.mail_id = add_request(connection)

    def events(self):
        with self.store.connect() as connection:
            return dict(connection.execute("SELECT id,status FROM delivery_events"))

    def event(self):
        with self.store.connect() as connection:
            connection.row_factory = sqlite3.Row
            return dict(connection.execute("SELECT * FROM delivery_events WHERE id=?", (self.event_id,)).fetchone())

    def test_exact_authoritative_projection_and_success(self):
        self.assertTrue(self.worker.step())
        event = self.event()
        payload = json.loads(event["prepared_payload"])
        self.assertEqual(payload["request_reference"], self.request_id)
        self.assertEqual(payload["manufacturing_file_reference"], self.request_id)
        self.assertEqual(payload["estimate"]["price"], 13.50)
        self.assertEqual(payload["estimate"]["quantity"], 2)
        self.assertEqual(payload["estimate"]["rotation_degrees"]["x"], -90)
        self.assertEqual(payload["estimate"]["provenance"]["slicer"]["runtime_filament_sha256"], "1" * 64)
        self.assertEqual(payload["contact"]["attribution"], {"utm_source": "synthetic-source"})
        for value in ("sentinel", "STL!", "authorization_token", "original_filename", "filament_cm3"):
            self.assertNotIn(value, event["prepared_payload"])
        self.assertEqual(json.loads(event["receipt"]), receipt(self.request_id))
        self.assertEqual(self.events(), {self.event_id: "delivered", self.mail_id: "awaiting_integration"})
        self.assertFalse(self.worker.step())

    def test_persisted_payload_and_file_decision_survive_timeout_and_restart(self):
        self.rpc.failure = "rpc_unavailable"
        self.worker.step()
        event = self.event()
        self.assertEqual(event["status"], "retry")
        self.assertGreaterEqual(event["next_attempt_at"], self.now + 5)
        self.assertLessEqual(event["next_attempt_at"], self.now + 10)
        self.assertFalse(self.worker.step())
        self.store.cleanup(now=1000)
        with self.store.connect() as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM manufacturing_files").fetchone()[0], 1)
            connection.execute("UPDATE lead_requests SET contact_json='{}',snapshot_json='{}'")
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute("UPDATE delivery_events SET prepared_payload='{}' WHERE id=?", (self.event_id,))
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute("UPDATE delivery_events SET destination='new' WHERE id=?", (self.event_id,))
        self.now = 1001
        self.rpc.failure = None
        resumed = DeliveryWorker(DeliveryOutbox(EstimateStore(self.settings), DESTINATION), self.rpc, self.limits,
                                 lambda: self.now)
        self.assertTrue(resumed.step())
        self.assertEqual(self.rpc.calls, [("send", json.loads(event["prepared_payload"])),
                                         ("lookup", self.request_id), ("send", json.loads(event["prepared_payload"]))])
        self.assertEqual(self.event()["prepared_payload"], event["prepared_payload"])
        self.assertEqual(self.event()["attempts"], 2)
        self.store.cleanup(now=self.now)
        self.assertEqual(self.events(), {})

    def test_commit_then_timeout_reconciles_without_resending(self):
        self.rpc.committed_timeout = True
        self.worker.step()
        self.assertEqual(self.event()["failure_code"], "rpc_timeout")
        self.now = 211
        self.worker.step()
        self.assertEqual([call for call, _ in self.rpc.calls], ["send", "lookup"])
        self.assertEqual(json.loads(self.event()["receipt"]), receipt(self.request_id, "already_processed"))

    def test_network_call_sees_committed_claim_and_no_sqlite_write_lock(self):
        def send(payload):
            with self.store.connect() as connection:
                connection.execute("BEGIN IMMEDIATE")
                state, persisted = connection.execute(
                    "SELECT status,prepared_payload FROM delivery_events WHERE id=?", (self.event_id,),
                ).fetchone()
                self.assertEqual((state, json.loads(persisted)), ("leased", payload))
                connection.rollback()
            return receipt(self.request_id)

        with patch.object(self.rpc, "send", side_effect=send):
            self.assertTrue(self.worker.step())
        self.assertEqual(self.event()["status"], "delivered")

    def test_shutdown_leaves_lease_for_reconciliation(self):
        self.rpc.failure = "shutdown"
        self.assertTrue(self.worker.step())
        self.assertEqual(self.event()["status"], "leased")
        self.rpc.results[self.request_id] = receipt(self.request_id, "already_processed")
        self.now += self.limits.lease_seconds
        self.assertTrue(self.worker.step())
        self.assertEqual([op for op, _ in self.rpc.calls], ["send", "lookup"])
        self.assertEqual(self.event()["status"], "delivered")

    def test_lease_fencing_with_competing_workers_and_recovery(self):
        def claim(_):
            return DeliveryOutbox(EstimateStore(self.settings), DESTINATION).claim(self.now, 60, 8)
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            claims = [claim for claim in pool.map(claim, range(16)) if claim]
        self.assertEqual(len(claims), 1)
        first = claims[0]
        self.assertFalse(self.outbox.finish(first, 260, "delivered", receipt=receipt(self.request_id)))
        self.rpc.results[self.request_id] = receipt(self.request_id, "already_processed")
        self.now = 260
        self.assertEqual(self.outbox.status(self.now)["expired_leases"], 1)
        self.worker.step()
        self.assertEqual(self.rpc.calls, [("lookup", self.request_id)])
        self.assertFalse(self.outbox.finish(first, self.now, "permanent_failure", code="authorization"))
        self.assertEqual(self.event()["status"], "delivered")

    def test_existing_schema_allows_parallel_readers_during_writer_contention(self):
        def read(_):
            return self.events()

        with self.store.connect() as writer:
            writer.execute("BEGIN IMMEDIATE")
            try:
                writer.execute("UPDATE delivery_events SET status='retry' WHERE id=?", (self.event_id,))
                with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
                    for events in pool.map(read, range(16)):
                        self.assertEqual(events[self.event_id], "awaiting_integration")
                with self.assertRaises(sqlite3.OperationalError) as raised:
                    self.worker.step()
                self.assertIn(raised.exception.sqlite_errorcode & 0xFF, (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED))
                self.assertEqual(self.rpc.calls, [])
            finally:
                writer.rollback()
        self.assertTrue(self.worker.step())
        self.assertEqual([op for op, _ in self.rpc.calls], ["send"])
        self.assertEqual(self.event()["status"], "delivered")

    def test_contended_finish_recovers_by_lookup_after_lease_expiry(self):
        send = self.rpc.send
        with self.store.connect() as writer:
            def send_then_hold_lock(payload):
                result = send(payload)
                writer.execute("BEGIN IMMEDIATE")
                return result

            try:
                with patch.object(self.rpc, "send", side_effect=send_then_hold_lock):
                    with self.assertRaises(sqlite3.OperationalError) as raised:
                        self.worker.step()
                self.assertIn(raised.exception.sqlite_errorcode & 0xFF, (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED))
                self.assertEqual(self.event()["status"], "leased")
            finally:
                writer.rollback()

        self.assertFalse(self.worker.step())
        self.now += self.limits.lease_seconds
        self.assertTrue(self.worker.step())
        self.assertEqual([op for op, _ in self.rpc.calls], ["send", "lookup"])
        self.assertEqual(self.event()["status"], "delivered")

    def test_transient_claim_contention_retries_only_lock_acquisition(self):
        with self.store.connect() as writer:
            writer.execute("BEGIN IMMEDIATE")

            def release(_):
                self.assertEqual(self.rpc.calls, [])
                writer.rollback()

            with patch("app.services.private_sqlite.sleep", side_effect=release) as pause:
                self.assertTrue(self.worker.step())
            pause.assert_called_once()
        self.assertEqual([op for op, _ in self.rpc.calls], ["send"])
        self.assertEqual(self.event()["status"], "delivered")

    def test_due_retries_precede_newer_requests_and_require_the_correct_receipt(self):
        self.rpc.failure = "rpc_unavailable"
        self.worker.step()
        self.now += 20
        with self.store.connect() as connection:
            newer_request, _, _ = add_request(connection, "email_estimate")
            connection.execute("UPDATE lead_requests SET created_at=? WHERE id=?", (self.now, newer_request))
        claim = self.outbox.claim(self.now, 60, 8)
        self.assertEqual(claim.event_id, self.event_id)
        with self.assertRaises(ValueError):
            self.outbox.finish(claim, self.now, "delivered", receipt=receipt(newer_request))
        self.assertEqual(self.event()["status"], "leased")

    def test_destination_change_blocks_any_rpc_and_replay_until_original_restored(self):
        self.rpc.failure = "rpc_unavailable"
        self.worker.step()
        prepared = self.event()["prepared_payload"]
        changed = DeliveryOutbox(self.store, replace(DESTINATION, installation="d" * 32))
        self.now = 211
        self.assertFalse(DeliveryWorker(changed, self.rpc, self.limits, lambda: self.now).step())
        self.assertEqual(self.event()["failure_code"], "destination_changed")
        self.assertFalse(changed.replay(self.event_id, self.now))
        self.assertFalse(self.outbox.replay(self.mail_id, self.now))
        self.assertTrue(self.outbox.replay(self.event_id, self.now))
        self.assertEqual(len(self.rpc.calls), 1)
        self.assertEqual(self.event()["prepared_payload"], prepared)
        self.assertEqual(self.event()["attempts"], 1)

    def test_validation_authorization_and_conflict_preserve_source(self):
        for error in ("validation", "authorization"):
            with self.subTest(error=error):
                self.rpc.failure = error
                self.worker.step()
                self.assertEqual(self.event()["status"], "permanent_failure")
                self.assertEqual(self.outbox.review(), [{"event_id": self.event_id, "state": "permanent_failure",
                                                         "attempts": len([1 for op, _ in self.rpc.calls if op == "send"]),
                                                         "code": error}])
                self.store.cleanup(now=1000)
                self.assertEqual(len(self.events()), 2)
                self.assertTrue(self.outbox.replay(self.event_id, self.now))
        with patch.object(self.rpc, "send", return_value={"status": "conflict", "code": "request_payload_changed"}):
            self.worker.step()
        self.assertEqual(self.event()["status"], "manual_review")
        self.assertEqual(self.event()["failure_code"], "request_payload_changed")

    def test_final_uncertainty_reconciles_and_not_found_remains_manual(self):
        self.worker.limits = replace(self.limits, max_attempts=1)
        self.rpc.failure = "rpc_unavailable"
        self.worker.step()
        self.now = 211
        self.worker.step()
        self.assertEqual([op for op, _ in self.rpc.calls], ["send", "lookup"])
        self.assertEqual(self.event()["status"], "manual_review")
        self.assertIsNone(self.event()["receipt"])

    def test_missing_or_expired_manufacturing_reference_is_frozen(self):
        self.now = 501
        self.worker.step()
        self.assertNotIn("manufacturing_file_reference", json.loads(self.event()["prepared_payload"]))

    def test_diagnostics_and_disabled_run_do_not_read_secret_or_log_evidence(self):
        with patch.dict(os.environ, {"COMMERCIAL_STORAGE_DIR": str(self.settings.storage_dir)}, clear=True):
            with patch("app.commercial_worker.read_destination", side_effect=AssertionError("secret read")):
                with patch("sys.argv", ["worker", "run"]), self.assertLogs("app.commercial_worker") as log:
                    self.assertEqual(main(), 0)
                self.assertNotIn("test-key", str(log.output))
                with patch("sys.argv", ["worker", "status"]), redirect_stdout(io.StringIO()) as output:
                    self.assertEqual(main(), 0)
        self.assertEqual(json.loads(output.getvalue())["pending"], 1)
        self.assertNotIn("customer", output.getvalue())

    def test_backoff_stays_within_cap(self):
        for attempt in (1, 2, 100000):
            self.assertTrue(5 <= backoff(attempt, 10, 30) <= 30)


class TestMigration(unittest.TestCase):
    def test_connection_setup_recovers_after_exclusive_lock_released(self):
        with tempfile.TemporaryDirectory() as directory:
            settings = CommercialFeatures(storage_dir=Path(directory))
            store = EstimateStore(settings)
            with store.connect() as writer:
                writer.execute("BEGIN EXCLUSIVE")
                with patch("app.services.private_sqlite.sleep", side_effect=lambda _: writer.rollback()) as pause:
                    with store.connect() as reader:
                        self.assertFalse(reader.in_transaction)
                        page_size = reader.execute("PRAGMA page_size").fetchone()[0]
                        maximum = reader.execute("PRAGMA max_page_count").fetchone()[0]
                        self.assertEqual(maximum, settings.max_database_bytes // page_size)
                pause.assert_called_once()

    def test_concurrent_initialization_exposes_only_the_complete_schema(self):
        with tempfile.TemporaryDirectory() as directory:
            settings = CommercialFeatures(storage_dir=Path(directory) / "new")
            ready = threading.Barrier(8)

            def open_store(_):
                ready.wait(timeout=5)
                with EstimateStore(settings).connect() as connection:
                    self.assertFalse(connection.in_transaction)
                    self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 3)
                    self.assertEqual(connection.execute("PRAGMA foreign_keys").fetchone()[0], 1)
                    self.assertEqual(connection.execute("PRAGMA secure_delete").fetchone()[0], 1)
                    self.assertEqual(connection.execute("SELECT COUNT(receipt) FROM delivery_events").fetchone()[0], 0)

            with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
                list(pool.map(open_store, range(8)))

    def test_unknown_version_and_unrecognized_database_are_rejected(self):
        for version, message in ((999, "Unsupported commercial schema version"), (0, "Unrecognized database")):
            with self.subTest(version=version), tempfile.TemporaryDirectory() as directory:
                database = Path(directory) / "estimates.sqlite3"
                database.touch(mode=0o600)
                with closing(sqlite3.connect(database, isolation_level=None)) as connection:
                    connection.execute("CREATE TABLE unrelated (value TEXT)")
                    connection.execute("INSERT INTO unrelated VALUES ('preserve')")
                    connection.execute(f"PRAGMA user_version={version}")
                    with self.assertRaisesRegex(ValueError, message):
                        with EstimateStore(CommercialFeatures(storage_dir=database.parent)).connect():
                            self.fail("An unsupported store was opened.")
                    self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], version)
                    self.assertEqual(connection.execute("SELECT value FROM unrelated").fetchone()[0], "preserve")

    def test_schema_two_preserves_held_and_email_rows(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "estimates.sqlite3"
            database.touch(mode=0o600)
            connection = sqlite3.connect(database)
            try:
                connection.execute("CREATE TABLE configuration_revisions(id TEXT PRIMARY KEY, private_digest TEXT)")
                connection.execute("CREATE TABLE estimate_snapshots(reference TEXT PRIMARY KEY)")
                migrate_leads(connection)
                _, odoo_id, email_id = add_request(connection, "email_estimate")
                connection.execute("PRAGMA user_version=2")
                connection.commit()
            finally:
                connection.close()
            store = EstimateStore(CommercialFeatures(storage_dir=Path(directory)))
            with store.connect() as migrated:
                self.assertEqual(migrated.execute("PRAGMA user_version").fetchone()[0], 3)
                for event_id in (odoo_id, email_id):
                    self.assertEqual(migrated.execute(
                        "SELECT status,attempts,prepared_payload,lease_token FROM delivery_events WHERE id=?", (event_id,),
                    ).fetchone(), ("awaiting_integration", 0, None, None))


@contextmanager
def rpc_server(respond):
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            params, method = xmlrpc.client.loads(self.rfile.read(int(self.headers["Content-Length"])))
            status, body = respond(self.path, params, method)
            self.send_response(status)
            self.end_headers()
            try:
                self.wfile.write(body)
            except OSError:
                pass

        def log_message(self, *_):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            yield replace(DESTINATION, origin=f"http://127.0.0.1:{server.server_port}")
        finally:
            server.shutdown()
            thread.join()


def xml_response(response):
    return xmlrpc.client.dumps(response if isinstance(response, xmlrpc.client.Fault) else (response,),
                               methodresponse=True).encode()


class TestRPC(unittest.TestCase):
    def test_attachment_upload_resumes_before_crm_delivery(self):
        size = MAX_STL_BYTES if os.environ.get("QUOTE_TEST_MAX_STL") == "1" else CHUNK_BYTES + 127
        stl = (b"solid fixture\nfacet normal 0 0 1\nouter loop\n"
               b"vertex 0 0 0\nvertex 1 0 0\nvertex 0 1 0\nendloop\nendfacet\nendsolid fixture\n")
        contents = stl.ljust(size, b" ")
        uploaded = bytearray()
        offsets = []
        lost_reply = False

        def respond(path, arguments, method):
            nonlocal lost_reply
            if method == "authenticate":
                return 200, xml_response(19)
            operation, args = arguments[-2:]
            if operation == "upload_manufacturing_chunk":
                _, reference, expected_sha, total, offset, encoded = args
                self.assertEqual((reference, expected_sha, total), (request_id, original["sha256"], len(contents)))
                offsets.append(offset)
                chunk = base64.b64decode(encoded, validate=True)
                if offset == len(uploaded):
                    uploaded.extend(chunk)
                else:
                    self.assertEqual(uploaded[offset:offset + len(chunk)], chunk)
                if not lost_reply:
                    lost_reply = True
                    return 503, b""
                status = "complete" if len(uploaded) == total else "staging"
                return 200, xml_response({"status": status, "request_reference": reference,
                                          "received_bytes": len(uploaded)})
            self.assertEqual(operation, "receive_request")
            self.assertEqual(uploaded, contents)
            return 200, xml_response(receipt(request_id))

        with tempfile.TemporaryDirectory() as directory:
            store = EstimateStore(CommercialFeatures(storage_dir=Path(directory)))
            now = int(time.time())
            with store.connect() as connection:
                request_id, _, _ = add_request(connection, expiry=now + 600, contents=contents)
                encoded, = connection.execute("SELECT snapshot_json FROM lead_requests WHERE id=?", (request_id,)).fetchone()
            original = {key: json.loads(encoded)["original_stl"][key] for key in ("sha256", "size_bytes")}
            payload = {"request_reference": request_id, "manufacturing_file_reference": request_id,
                       "estimate": {"original_stl": original}}
            with rpc_server(respond) as destination:
                with self.assertRaises(RpcFailure):
                    OdooRPC(destination, 4, threading.Event(), store=store).send(payload)
                self.assertEqual(OdooRPC(destination, 4, threading.Event(), store=store).send(payload),
                                 receipt(request_id))
            self.assertEqual(offsets, [0, *range(0, size, CHUNK_BYTES)])

    def test_secret_permissions_and_verified_https_requirement(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "odoo.json"
            path.write_text(json.dumps({
                "url": "https://ODOO.example.test:443/", "database": DESTINATION.database, "login": DESTINATION.login,
                "api_key": DESTINATION.api_key, "installation_reference": DESTINATION.installation,
            }))
            path.chmod(0o600)
            self.assertEqual(read_destination(str(path), "production"), DESTINATION)
            self.assertNotIn("test-key", repr(DESTINATION))
            link = path.with_name("link")
            link.symlink_to(path)
            for url in ("http://odoo.example.test", "https://a:b@odoo.example.test", "https://odoo.example.test/?"):
                path.write_text(path.read_text().replace("https://ODOO.example.test:443/", url))
                with self.assertRaisesRegex(ValueError, "^Invalid private Odoo destination configuration.$"):
                    read_destination(str(path), "production")
                path.write_text(path.read_text().replace(url, "https://ODOO.example.test:443/"))
            path.chmod(0o644)
            for candidate in (path, link):
                with self.assertRaises(ValueError):
                    read_destination(str(candidate), "production")

    def test_wire_methods_receipt_identity_faults_size_and_no_redirects(self):
        request_id = "1" * 32
        calls = []
        response = [200, xml_response(receipt(request_id))]

        def respond(path, arguments, method):
            calls.append((path, method, arguments))
            if method == "authenticate":
                return 200, xml_response(19)
            return tuple(response)

        with rpc_server(respond) as destination:
            rpc = OdooRPC(destination, 4, threading.Event())
            self.assertEqual(rpc.send({"request_reference": request_id}), receipt(request_id))
            self.assertEqual(calls[-1][2], ("synthetic_db", 19, "test-key", MODEL, "receive_request",
                                            [{"request_reference": request_id}]))
            for invalid_response, code in (
                ((200, xml_response(receipt("2" * 32))), "invalid_response"),
                ((200, xml_response({"status": "not_found"})), "invalid_response"),
                ((200, xml_response(xmlrpc.client.Fault(2, "private-fault-sentinel"))), "validation"),
                ((200, xml_response(xmlrpc.client.Fault(4, "private-fault-sentinel"))), "authorization"),
                ((200, b" " * (MAX_RESPONSE + 1)), "invalid_response"),
                ((200, b'<!DOCTYPE methodResponse SYSTEM "http://example.test/remote">'), "invalid_response"),
                ((302, b""), "rpc_unavailable"),
            ):
                with self.subTest(code=code):
                    response[:] = invalid_response
                    with self.assertRaisesRegex(RpcFailure, f"^{code}$"):
                        rpc.send({"request_reference": request_id})
            response[:] = [200, xml_response({"status": "not_found"})]
            self.assertEqual(rpc.lookup(request_id), {"status": "not_found"})
            self.assertEqual(calls[-1][2][-2:], ("get_request_status", [destination.installation, request_id]))
            response[:] = [200, xml_response(receipt(request_id))]
            with self.assertRaisesRegex(RpcFailure, "^invalid_response$"):
                rpc.lookup(request_id)
            self.assertTrue(all(path in {"/xmlrpc/2/common", "/xmlrpc/2/object"} for path, _, _ in calls))

    def test_wall_deadline_and_shutdown_interrupt_blocked_rpc(self):
        def respond(*_):
            time.sleep(3)
            return 200, xml_response(19)

        with rpc_server(respond) as destination:
            stop = threading.Event()
            rpc = OdooRPC(destination, 1, stop)
            started = time.monotonic()
            with self.assertRaisesRegex(RpcFailure, "^rpc_timeout$"):
                rpc.lookup("1" * 32)
            self.assertLess(time.monotonic() - started, 2.5)
            stop.set()
            with self.assertRaisesRegex(RpcFailure, "^shutdown$"):
                rpc.lookup("1" * 32)


if __name__ == "__main__":
    unittest.main()
