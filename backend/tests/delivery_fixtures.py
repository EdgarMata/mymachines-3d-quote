"""Synthetic source rows with the same shape as persisted estimate snapshots."""

import hashlib
import json
import uuid


def add_request(connection, kind="manufacturing_quote", estimate_reference=None, *, expiry=500,
                contents=b"STL!", filename=None):
    request_id, event_id, mail_id = (uuid.uuid4().hex for _ in range(3))
    estimate_reference = estimate_reference or uuid.uuid4().hex
    revision = "a" * 32
    contact = {
        "email": "customer@example.test", "full_name": "Synthetic Customer",
        "privacy_notice_version": "synthetic-v1", "privacy_acknowledged": True,
        "privacy_recorded_at": 100, "marketing_consent": False,
        "privacy_notice_text": "private-notice-sentinel", "authorization_token": "private-token-sentinel",
        "attribution": {"utm_source": "synthetic-source", "other": "private-utm-sentinel"},
    }
    if kind == "manufacturing_quote":
        contact.update(company="Synthetic Company", phone="", additional_requirements="Plain text")
    stl = {"size_bytes": len(contents), "sha256": hashlib.sha256(contents).hexdigest()}
    snapshot = {
        "schema_version": 1,
        "currency": "EUR",
        "original_stl": {**stl, "path": "private-path-sentinel"},
        "estimate": {
            "status": "estimated", "material": "PLA", "quality": "standard", "quantity": 2,
            "orientation": {"dimensions_mm": {"x": 20, "y": 30, "z": 4},
                            "rotation_degrees": {"x": -90, "y": 0, "z": 0}},
            "machine_selection": {"selected_machine": {"id": "test_machine"}},
            "slicing": {"print_time_seconds": 280, "filament_g": 6, "filament_mm": 180, "filament_cm3": None},
            "pricing": {"selling_price_eur": 13.50, "internal": "private-price-sentinel"},
            "filename": "untrusted-name-sentinel.stl",
        },
        "provenance": {
            "application": {"version": "0.3.0", "source_sha256": "c" * 64},
            "slicer": {"name": "OrcaSlicer", "build": {"version": "2.4.2", "architecture": "amd64"},
                       "runtime_filament_sha256": "1" * 64, "extraneous": "private-provenance-sentinel"},
            "technical_configuration_sha256": "d" * 64,
            "profiles_sha256": {"printer": "e" * 64, "process": "f" * 64, "filament": "0" * 64},
        },
    }
    if filename is not None:
        snapshot["original_stl"]["filename"] = filename
    connection.execute("INSERT OR IGNORE INTO configuration_revisions VALUES (?,?)", (revision, "synthetic-digest"))
    connection.execute(
        "INSERT INTO lead_requests VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        (request_id, estimate_reference, kind, "synthetic-contact", request_id, "synthetic-fingerprint",
         100, expiry, revision, None, json.dumps(contact), json.dumps(snapshot)),
    )
    for identifier, target in ((event_id, "odoo"), (mail_id, "email")):
        connection.execute("INSERT INTO delivery_events(id,request_id,target,status) VALUES (?,?,?,?)",
                           (identifier, request_id, target, "awaiting_integration"))
    if kind == "manufacturing_quote":
        connection.execute("INSERT INTO manufacturing_files VALUES (?,?,?,?,?)",
                           (request_id, stl["sha256"], stl["size_bytes"], expiry, contents))
    return request_id, event_id, mail_id
