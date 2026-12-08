"""Exercise real XML-RPC requests and independent transactions over loopback."""

from concurrent.futures import ThreadPoolExecutor
from base64 import b64encode
from hashlib import sha256
import json
import threading
import xmlrpc.client

from fixtures import request


ROOT = "http://127.0.0.1:8069"
DATABASE = "quote_test"
MODEL = "my_3d_quote.installation"
with open("/tmp/mm010c1-rpc.json", encoding="utf-8") as file:
    config = json.load(file)
installation = config["installation"]
with xmlrpc.client.ServerProxy(f"{ROOT}/xmlrpc/2/common") as common:
    assert common.authenticate(DATABASE, config["login"], config["key"], {}) == config["uid"]


def call(method, *args, key=None, model=MODEL):
    with xmlrpc.client.ServerProxy(f"{ROOT}/xmlrpc/2/object") as proxy:
        return proxy.execute_kw(DATABASE, config["uid"], key or config["key"], model, method, list(args))


def race(*deliveries):
    gate = threading.Barrier(len(deliveries), timeout=10)

    def send(payload):
        gate.wait()
        return call("receive_request", payload)

    with ThreadPoolExecutor(max_workers=len(deliveries)) as pool:
        return list(pool.map(send, deliveries))


# Use separate RPC transactions so the Portal environment owns the cursor flush.
email = request(installation)
quote = request(installation, "manufacturing_quote", email["estimate_reference"])
created = call("receive_request", email)
assert created["status"] == "processed" and created["crm_type"] == "lead"
promoted = call("receive_request", quote)
assert promoted["status"] == "processed" and promoted["crm_type"] == "opportunity"
assert promoted["crm_id"] == created["crm_id"]
for payload in (email, quote):
    duplicate = call("receive_request", payload)
    assert duplicate == call("get_request_status", installation, payload["request_reference"])
    assert duplicate["status"] == "already_processed"
    assert duplicate["crm_id"] == created["crm_id"] and duplicate["crm_type"] == "opportunity"

for promote in (False, True):
    email = request(installation)
    quote = request(installation, "manufacturing_quote", email["estimate_reference"])
    raw = b"solid timing\nendsolid timing\n"
    original = {"sha256": sha256(raw).hexdigest(), "size_bytes": len(raw)}
    for payload in (email, quote):
        payload["contact"]["email"] = "attachment-timing@example.test"
        payload["estimate"]["original_stl"] = original
    quote["original_filename"] = "timing.stl"
    quote["manufacturing_file_reference"] = quote["request_reference"]
    lead = call("receive_request", email) if promote else None
    staged = call("upload_manufacturing_chunk", installation, quote["request_reference"],
                  original["sha256"], len(raw), 0, b64encode(raw).decode("ascii"))
    assert staged["status"] == "complete"
    result = call("receive_request", quote)
    assert result["status"] == "processed" and result["crm_type"] == "opportunity"
    assert lead is None or result["crm_id"] == lead["crm_id"]

for _ in range(5):
    email = request(installation)
    quote = request(installation, "manufacturing_quote", email["estimate_reference"])
    results = race(email, email, quote, quote)
    assert sorted(result["status"] for result in results) == ["already_processed"] * 2 + ["processed"] * 2
    assert len({result["crm_id"] for result in results}) == 1
    for payload in (email, quote):
        result = call("get_request_status", installation, payload["request_reference"])
        assert result["status"] == "already_processed" and result["crm_type"] == "opportunity"

try:
    call("receive_request", request(installation), key="invalid-test-key")
except xmlrpc.client.Fault as fault:
    assert fault.faultCode == 3, "Unexpected authentication fault"
else:
    raise AssertionError("Invalid API key accepted")

try:
    call("search", [], model="crm.lead")
except xmlrpc.client.Fault as fault:
    assert fault.faultCode == 4, "Unexpected CRM access fault"
else:
    raise AssertionError("Direct CRM access allowed")

invalid = request(installation)
invalid["contact"]["privacy_acknowledged"] = False
try:
    call("receive_request", invalid)
except xmlrpc.client.Fault as fault:
    assert fault.faultCode == 2, "Unexpected validation fault"
else:
    raise AssertionError("Malformed request accepted")

print("XML-RPC CRM automation promotion, authentication, direct-access rejection and five concurrent scenarios passed.")
