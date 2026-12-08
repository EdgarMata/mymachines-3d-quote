"""Disposable Odoo test. The loopback relay drops a reply after Odoo commits."""

from contextlib import contextmanager
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sys
import tempfile
import threading
import time
import xmlrpc.client

from app.commercial_worker import DeliveryWorker, WorkerLimits
from app.services.commercial_features import CommercialFeatures
from app.services.delivery_outbox import DeliveryOutbox
from app.services.estimate_store import EstimateStore
from app.services.email_delivery import EmailDestination, EmailOutbox, EmailRPC
from app.services.odoo_delivery import CHUNK_BYTES, MAX_STL_BYTES, OdooRPC, read_destination
from delivery_fixtures import add_request


@contextmanager
def odoo_relay():
    operations = []
    committed = threading.Event()

    class Relay(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers["Content-Length"])
            if length > 192 * 1024:
                self.send_error(413)
                return
            body = self.rfile.read(length)
            params, method = xmlrpc.client.loads(body)
            operation = params[4] if method == "execute_kw" else method
            operations.append(operation)
            connection = http.client.HTTPConnection("odoo", 8069, timeout=15)
            try:
                connection.request("POST", self.path, body, {"Content-Type": "text/xml"})
                result = connection.getresponse()
                reply = result.read()
                result_status = result.status
            finally:
                connection.close()
            if operation == "receive_request" and not committed.is_set():
                values, _ = xmlrpc.client.loads(reply)
                if values[0]["status"] == "processed":
                    committed.set()
                    time.sleep(10)  # Exceed the client deadline after a committed transaction.
                    return
            self.send_response(result_status)
            self.send_header("Content-Type", "text/xml")
            self.end_headers()
            self.wfile.write(reply)

        def log_message(self, *_):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Relay) as server:
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}", operations, committed
        finally:
            server.shutdown()
            thread.join()


def run():
    config = json.load(sys.stdin)
    with tempfile.TemporaryDirectory() as directory, odoo_relay() as (origin, operations, committed):
        root = Path(directory)
        secret = root / "odoo.json"
        secret.touch(mode=0o600)
        secret.write_text(json.dumps({
            "url": origin, "database": "quote_test", "login": config["login"],
            "api_key": config["key"], "installation_reference": config["installation"],
        }))
        destination = read_destination(secret, "development")
        settings = CommercialFeatures(storage_dir=root / "storage")
        store = EstimateStore(settings)
        now = 200
        limits = WorkerLimits(rpc_seconds=8, lease_seconds=300)
        stop = threading.Event()
        rpc = OdooRPC(destination, limits.rpc_seconds, stop, store=store, lease_seconds=limits.lease_seconds)
        worker = DeliveryWorker(DeliveryOutbox(store, destination), rpc, limits, lambda: now)
        with store.connect() as connection:
            stl = (b"solid timing\nfacet normal 0 0 1\nouter loop\n"
                   b"vertex 0 0 0\nvertex 1 0 0\nvertex 0 1 0\nendloop\nendfacet\nendsolid timing\n")
            manufacture, event_id, mail = add_request(
                connection, estimate_reference="f" * 32, expiry=int(time.time()) + 600,
                contents=stl.ljust(MAX_STL_BYTES, b" "), filename="complete-50-mib.stl",
            )
        assert worker.step() and committed.is_set()
        with store.connect() as connection:
            status, code, payload = connection.execute(
                "SELECT status,failure_code,prepared_payload FROM delivery_events WHERE id=?", (event_id,),
            ).fetchone()
        assert (status, code) == ("retry", "rpc_timeout")
        now += 20
        restarted = DeliveryWorker(DeliveryOutbox(EstimateStore(settings), destination),
                                   OdooRPC(destination, limits.rpc_seconds, stop), limits, lambda: now)
        assert restarted.step()
        assert operations == (["authenticate"] + ["upload_manufacturing_chunk"] * (MAX_STL_BYTES // CHUNK_BYTES)
                              + ["receive_request", "authenticate", "get_request_status"])
        with store.connect() as connection:
            status, encoded, persisted = connection.execute(
                "SELECT status,receipt,prepared_payload FROM delivery_events WHERE id=?", (event_id,),
            ).fetchone()
            assert status == "delivered" and persisted == payload
            assert connection.execute("SELECT status,attempts FROM delivery_events WHERE id=?",
                                      (mail,)).fetchone() == ("awaiting_integration", 0)
            _, email_event, another_mail = add_request(
                connection, "email_estimate", estimate_reference="f" * 32,
                contents=stl.ljust(MAX_STL_BYTES, b" "),
            )
        original = json.loads(encoded)
        assert original["request_reference"] == manufacture and original["status"] == "already_processed"
        assert rpc.send(json.loads(payload)) == original
        assert restarted.step()
        with store.connect() as connection:
            status, code, late_receipt = connection.execute(
                "SELECT status,failure_code,receipt FROM delivery_events WHERE id=?", (email_event,),
            ).fetchone()
            assert status == "delivered", (status, code)
            late = json.loads(late_receipt)
            assert connection.execute("SELECT attempts FROM delivery_events WHERE id=?", (another_mail,)).fetchone() == (0,)
        assert late["crm_id"] == original["crm_id"] and late["crm_type"] == "opportunity"
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        secret = root / "odoo.json"
        secret.touch(mode=0o600)
        secret.write_text(json.dumps({
            "url": "http://odoo:8069", "database": "quote_test", "login": config["login"],
            "api_key": config["key"], "installation_reference": config["installation"],
        }))
        email_destination = EmailDestination(read_destination(secret, "development"), config["email_policy"])
        store = EstimateStore(CommercialFeatures(storage_dir=root / "storage"))
        now = 200
        customer = EmailOutbox(store, email_destination)
        internal = EmailOutbox(store, email_destination, "email_internal")
        for kind in ("email_estimate", "manufacturing_quote"):
            with store.connect() as connection:
                reference, crm_event, mail_event = add_request(connection, kind)
            if kind == "email_estimate":
                assert not customer.claim(now, 60, 2)
            assert customer.admit(mail_event, now)
            targets = ((customer, "email"), (internal, "email_internal")) if kind == "manufacturing_quote" else (
                (customer, "email"),)
            for outbox, target in targets:
                rpc = EmailRPC(email_destination, target, 8, stop)
                assert DeliveryWorker(outbox, rpc, limits, lambda: now).step()
                assert rpc.lookup(reference) == {
                    "status": "already_processed", "request_reference": reference, "mail_state": "outgoing",
                }
            with store.connect() as connection:
                assert connection.execute("SELECT status,attempts FROM delivery_events WHERE id=?",
                                          (crm_event,)).fetchone() == ("awaiting_integration", 0)
    print("Independent email worker RPC accepted all three messages into the Odoo queue.")
    print("Odoo worker E2E passed: authoritative delivery, timeout after commit, restart reconciliation and late email intent.")


if __name__ == "__main__":
    run()
