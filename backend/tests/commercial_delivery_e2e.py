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
from app.services.odoo_delivery import OdooRPC, read_destination
from delivery_fixtures import add_request


@contextmanager
def odoo_relay():
    operations = []
    committed = threading.Event()

    class Relay(BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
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
        limits = WorkerLimits(rpc_seconds=8, lease_seconds=30)
        stop = threading.Event()
        rpc = OdooRPC(destination, limits.rpc_seconds, stop)
        worker = DeliveryWorker(DeliveryOutbox(store, destination), rpc, limits, lambda: now)
        with store.connect() as connection:
            manufacture, event_id, mail = add_request(connection, estimate_reference="f" * 32)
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
        assert operations == ["authenticate", "receive_request", "authenticate", "get_request_status"]
        with store.connect() as connection:
            status, encoded, persisted = connection.execute(
                "SELECT status,receipt,prepared_payload FROM delivery_events WHERE id=?", (event_id,),
            ).fetchone()
            assert status == "delivered" and persisted == payload
            assert connection.execute("SELECT status,attempts FROM delivery_events WHERE id=?",
                                      (mail,)).fetchone() == ("awaiting_integration", 0)
            _, email_event, another_mail = add_request(connection, "email_estimate", estimate_reference="f" * 32)
        original = json.loads(encoded)
        assert original["request_reference"] == manufacture and original["status"] == "already_processed"
        assert rpc.send(json.loads(payload)) == original
        assert restarted.step()
        with store.connect() as connection:
            late = json.loads(connection.execute("SELECT receipt FROM delivery_events WHERE id=?",
                                                 (email_event,)).fetchone()[0])
            assert connection.execute("SELECT attempts FROM delivery_events WHERE id=?", (another_mail,)).fetchone() == (0,)
        assert late["crm_id"] == original["crm_id"] and late["crm_type"] == "opportunity"
    print("Odoo worker E2E passed: authoritative delivery, timeout after commit, restart reconciliation and late email intent.")


if __name__ == "__main__":
    run()
