"""Submit an exact 50 MiB synthetic STL and verify durable capture."""

import hashlib
from http.client import HTTPConnection
import json
from pathlib import Path
import sqlite3
import time

import trimesh


LIMIT = 50 * 1024**2
BOUNDARY = "qualification-stl"
END = f"\r\n--{BOUNDARY}--\r\n".encode()
PAYLOAD = trimesh.creation.box(extents=[10, 20, 30]).export(file_type="stl_ascii").encode() + b"\n"


def stl_chunks():
    yield PAYLOAD
    line = b" " * 1023 + b"\n"
    count, trailing = divmod(LIMIT - len(PAYLOAD), len(line))
    for offset in range(0, count, 64):
        yield line * min(64, count - offset)
    if trailing:
        yield b" " * trailing


def request(method, path, *, headers=None, body=None):
    connection = HTTPConnection("frontend", timeout=100)
    start = time.monotonic()
    try:
        connection.request(method, "/api" + path, headers=headers or {}, body=body)
        response = connection.getresponse()
        data = response.read()
        content_type = response.headers.get_content_type()
        payload = json.loads(data) if content_type == "application/json" else {}
        return response.status, payload, time.monotonic() - start
    finally:
        connection.close()


def submit(path, *, metadata=None, headers=None):
    prefix = b""
    if metadata is not None:
        prefix = (f'--{BOUNDARY}\r\nContent-Disposition: form-data; name="metadata"\r\n\r\n'.encode()
                  + json.dumps(metadata).encode() + b"\r\n")
    prefix += (f'--{BOUNDARY}\r\nContent-Disposition: form-data; name="file"; filename="synthetic.stl"\r\n'
               'Content-Type: model/stl\r\n\r\n').encode()

    def body():
        yield prefix
        yield from stl_chunks()
        yield END

    return request("POST", path, body=body(), headers={
        "Content-Type": f"multipart/form-data; boundary={BOUNDARY}",
        "Content-Length": str(len(prefix) + LIMIT + len(END)),
        **(headers or {}),
    })


def main():
    route_table = Path("/proc/net/route").read_text().splitlines()[1:]
    assert all(line.split()[1] != "00000000" for line in route_table)
    status, options, _ = request("GET", "/commercial/options")
    assert status == 200 and options["manufacturing_quote"]
    status, estimate, elapsed = submit("/estimate")
    assert status == 200 and estimate["status"] == "estimated", status
    print(f"50 MiB estimate with real slicing: {elapsed:.3f}s", flush=True)

    commercial = estimate["commercial"]
    metadata = {
        "estimate_reference": commercial["estimate_reference"],
        "email": "synthetic-one@example.test",
        "full_name": "Synthetic Operator",
        "privacy_acknowledged": True,
        "privacy_notice_version": options["privacy_notice"]["version"],
        "marketing_consent": False,
    }
    auth = {"Authorization": "Bearer " + commercial["authorization_token"]}
    path = "/commercial/requests/manufacturing-quote"
    status, _, elapsed = submit(path, metadata=metadata,
                                headers={**auth, "Idempotency-Key": "qualification-stl-0001"})
    assert status == 202, status
    print(f"50 MiB manufacturing retention: {elapsed:.3f}s", flush=True)
    metadata["email"] = "synthetic-two@example.test"
    status, _, elapsed = submit(path, metadata=metadata,
                                headers={**auth, "Idempotency-Key": "qualification-stl-0002"})
    assert status == 503, status
    print(f"Capacity rejection: {elapsed:.3f}s", flush=True)

    expected = hashlib.sha256()
    for data in stl_chunks():
        expected.update(data)
    with sqlite3.connect("file:/persist/estimates.sqlite3?mode=ro", uri=True) as db:
        db.execute("PRAGMA query_only=ON")
        (row, size, stored_digest), = db.execute("SELECT rowid, size_bytes, sha256 FROM manufacturing_files")
        with db.blobopen("manufacturing_files", "contents", row, readonly=True) as blob:
            actual = hashlib.sha256()
            while data := blob.read(1024**2):
                actual.update(data)
        assert size == LIMIT
        assert stored_digest == actual.hexdigest() == expected.hexdigest()
        assert db.execute("SELECT count(*) FROM lead_requests").fetchone() == (1,)
        assert db.execute("SELECT count(*) FROM delivery_events").fetchone() == (2,)
        assert db.execute("SELECT count(*) FROM request_idempotency").fetchone() == (1,)
        assert db.execute("SELECT status, attempts FROM delivery_events WHERE target='email'").fetchall() == [
            ("awaiting_integration", 0)
        ]
        assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
    print("PASS: exact retained STL, atomic capacity rejection and untouched held email.")


if __name__ == "__main__":
    main()
