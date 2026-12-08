"""Local-only commercial capture and optional measurement of durable requests."""

import hashlib
import hmac
import json
import re
import time
import uuid

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.api_config import load_api_settings
from app.services.estimate_inputs import canonical_json, digest
from app.services import commercial_analytics
from app.services.campaign_attribution import approved_campaign, campaign_available
from app.services.odoo_delivery import sanitize_stl_filename


PRIVACY_VERSION = "commercial-preview-v1"
PRIVACY_TEXT = (
    "This local preview stores your contact details and estimate to prepare the request you select. "
    "Manufacturing requests also store your original STL for technical review. "
    "Requests and manufacturing files have a configured retention period. "
    "An unresolved Odoo delivery can hold them beyond that period. "
    "No email or CRM delivery is active yet. Marketing permission is optional and separate. "
    "This preview notice must be reviewed before production activation."
)


def privacy_version(settings):
    # Only public notice terms; never fingerprint private costs into this value.
    terms = {"text": PRIVACY_TEXT, "requests": settings.request_retention_seconds,
             "files": settings.manufacturing_retention_seconds}
    return PRIVACY_VERSION + "-" + digest(canonical_json(terms).encode())[:16]


class Attribution(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    utm_source: str = Field(default="", max_length=128)
    utm_medium: str = Field(default="", max_length=128)
    utm_campaign: str = Field(default="", max_length=128)
    utm_term: str = Field(default="", max_length=128)
    utm_content: str = Field(default="", max_length=128)

    @field_validator("*")
    @classmethod
    def safe_attribution(cls, value):
        if any(ord(char) < 32 or ord(char) == 127 for char in value):
            raise ValueError("Invalid attribution.")
        return value


class EmailLead(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    estimate_reference: str = Field(pattern=r"^[0-9a-f]{32}$")
    email: str = Field(min_length=3, max_length=254)
    full_name: str = Field(default="", max_length=120)
    privacy_notice_version: str = Field(max_length=80)
    privacy_acknowledged: bool
    marketing_consent: bool = False
    attribution: Attribution | None = None

    @field_validator("email")
    @classmethod
    def valid_email(cls, value):
        # Practical mailbox syntax, without adding an email validation dependency.
        if value.count("@") != 1 or not value.isascii():
            raise ValueError("Invalid email.")
        local, domain = value.rsplit("@", 1)
        if (len(local) > 64 or not re.fullmatch(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+", local)
                or local.startswith(".") or local.endswith(".") or ".." in local
                or "." not in domain or any(not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", label)
                                            for label in domain.split("."))):
            raise ValueError("Invalid email.")
        return local + "@" + domain.lower()

    @field_validator("full_name")
    @classmethod
    def valid_name(cls, value):
        if any(ord(char) < 32 or ord(char) == 127 for char in value):
            raise ValueError("Invalid name.")
        return value


class ManufacturingLead(EmailLead):
    full_name: str = Field(min_length=1, max_length=120)
    company: str = Field(default="", max_length=160)
    phone: str = Field(default="", max_length=40)
    additional_requirements: str = Field(default="", max_length=2000)

    @field_validator("company", "phone")
    @classmethod
    def safe_contact_text(cls, value):
        return cls.valid_name(value)

    @field_validator("additional_requirements")
    @classmethod
    def safe_text(cls, value):
        if any((ord(char) < 32 and char not in "\n\t") or ord(char) == 127 for char in value):
            raise ValueError("Invalid text.")
        return value


def parse_lead(raw, kind):
    def invalid_constant(_):
        raise ValueError("Invalid JSON constant.")
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("Duplicate field.")
            result[key] = value
        return result
    try:
        model = ManufacturingLead if kind == "manufacturing_quote" else EmailLead
        value = model.model_validate(json.loads(raw, object_pairs_hook=unique, parse_constant=invalid_constant))
    except (ValueError, TypeError):
        raise HTTPException(422, "Invalid commercial request fields.") from None
    if not value.privacy_acknowledged:
        raise HTTPException(409, "Please review the current privacy notice before submitting.")
    return value


def preview_enabled(settings):
    # The private worker does not authorize public commercial capture.
    return settings.lead_capture and settings.requests and load_api_settings().environment == "development"


def authorized_snapshot(connection, reference, token, now):
    row = connection.execute("SELECT token_hash, expires_at, payload, configuration_revision "
                             "FROM estimate_snapshots WHERE reference=?", (reference,)).fetchone()
    expected = row[0] if row else "0" * 64
    if (not hmac.compare_digest(hashlib.sha256(token.encode()).hexdigest(), expected)
            or row is None or row[1] <= now):
        raise HTTPException(403, "This estimate authorization is invalid or expired. Please calculate a new estimate.")
    return json.loads(row[2]), row[3]


def capacity(connection, settings):
    count = connection.execute("SELECT COUNT(*) FROM lead_requests").fetchone()[0]
    stored = connection.execute("SELECT COALESCE(SUM(size_bytes),0) FROM manufacturing_files").fetchone()[0]
    return count, stored


def manufacturing_database_reserve():
    from app.services.upload_validation import MAX_UPLOAD_SIZE_BYTES

    # Allow for overflow-page headers, rounding and the request's metadata.
    return MAX_UPLOAD_SIZE_BYTES + (MAX_UPLOAD_SIZE_BYTES + 31) // 32 + 256 * 1024


def manufacturing_limit_supported(settings):
    from app.services.upload_validation import MAX_UPLOAD_SIZE_BYTES

    return (settings.max_manufacturing_bytes >= MAX_UPLOAD_SIZE_BYTES
            and settings.max_database_bytes >= manufacturing_database_reserve())


def public_options(settings, *, readonly=False):
    from app.services.estimate_store import EstimateStore
    disabled = {"email_estimate": False, "manufacturing_quote": False,
                "analytics": commercial_analytics.available(settings),
                "campaign_attribution": campaign_available(settings)}
    if not preview_enabled(settings):
        return disabled
    try:
        store = EstimateStore(settings)
        with (store.connect(readonly=True) if readonly else store.connect()) as connection:
            count, stored = capacity(connection, settings)
            pages = connection.execute("PRAGMA page_count").fetchone()[0]
            free = connection.execute("PRAGMA freelist_count").fetchone()[0]
            size = connection.execute("PRAGMA page_size").fetchone()[0]
        if count >= settings.max_requests or (pages - free) * size + 16384 > settings.max_database_bytes:
            return disabled
    except Exception:
        return disabled
    return {**disabled, "email_estimate": True,
            "manufacturing_quote": manufacturing_limit_supported(settings) and stored < settings.max_manufacturing_bytes,
            "development_preview": True, "privacy_notice": {"version": privacy_version(settings), "text": PRIVACY_TEXT,
                "request_retention_days": settings.request_retention_seconds / 86400,
                "manufacturing_retention_days": settings.manufacturing_retention_seconds / 86400}}


def create_lead(settings, kind, data, token, key, contents=None, now=None, *,
                measure=False, campaign=None, filename=None):
    from app.services.estimate_store import EstimateStore
    now = int(time.time()) if now is None else now
    if data.privacy_notice_version != privacy_version(settings):
        raise HTTPException(409, "Please review the current privacy notice before submitting.")
    if data.attribution is not None and not settings.campaign_attribution:
        raise HTTPException(422, "Campaign attribution is disabled.")
    clean_filename = None
    if filename is not None:
        if kind != "manufacturing_quote":
            raise HTTPException(422, "Invalid commercial request fields.")
        clean_filename = sanitize_stl_filename(filename)
        if clean_filename is None:
            raise HTTPException(422, "Invalid commercial request fields.")
    contact = data.model_dump(mode="json", exclude={"estimate_reference"})
    identity = digest(data.email.casefold().encode())
    fingerprint = digest(canonical_json({"kind": kind, "contact": contact}).encode())
    key_hash = digest(key.encode())
    store = EstimateStore(settings)
    with store.connect() as connection:
        connection.execute("BEGIN IMMEDIATE")
        try:
            snapshot, revision = authorized_snapshot(connection, data.estimate_reference, token, now)
            if kind == "manufacturing_quote":
                original = snapshot["original_stl"]
                if contents is None or len(contents) != original["size_bytes"] or digest(contents) != original["sha256"]:
                    raise HTTPException(422, "The STL must match the original file used for this estimate.")
                if clean_filename is not None:
                    original["filename"] = clean_filename
            existing = connection.execute("SELECT request_id, request_idempotency.fingerprint, expires_at "
                                          "FROM request_idempotency JOIN lead_requests ON lead_requests.id=request_id "
                                          "WHERE request_idempotency.estimate_reference=? AND key_hash=?",
                                          (data.estimate_reference, key_hash)).fetchone()
            if existing is None:
                existing = connection.execute("SELECT id, fingerprint, expires_at FROM lead_requests WHERE estimate_reference=? "
                                              "AND kind=? AND email_identity=?", (data.estimate_reference, kind, identity)).fetchone()
            if existing is not None:
                if existing[2] <= now:
                    raise HTTPException(409, "The previous request has expired. Please calculate a new estimate.")
                if existing[1] != fingerprint:
                    raise HTTPException(409, "A different request already exists. Please keep the original request details.")
                connection.execute("INSERT OR IGNORE INTO request_idempotency VALUES (?,?,?,?)",
                                   (data.estimate_reference, key_hash, existing[0], fingerprint))
                connection.execute("COMMIT")
                return receipt(existing[0])
            if contents is not None and len(contents) > settings.max_manufacturing_bytes:
                raise HTTPException(413, "This model exceeds the configured manufacturing storage limit.")
            if kind == "manufacturing_quote" and not manufacturing_limit_supported(settings):
                raise HTTPException(503, "Commercial storage capacity is temporarily unavailable. Your estimate is still valid.")
            store._expire(connection, now)
            count, stored = capacity(connection, settings)
            if count >= settings.max_requests or (contents is not None and stored + len(contents) > settings.max_manufacturing_bytes):
                raise HTTPException(503, "Commercial storage capacity is temporarily unavailable. Your estimate is still valid.")
            request_id = uuid.uuid4().hex
            previous = connection.execute("SELECT id FROM lead_requests WHERE estimate_reference=? AND email_identity=? "
                                          "AND kind='email_estimate'", (data.estimate_reference, identity)).fetchone()
            captured_campaign = approved_campaign(settings, campaign) if campaign == snapshot.get("preview_campaign") else None
            contact["attribution"] = captured_campaign
            # Freeze the purpose-specific choice at durable capture. Later
            # worker measurements cannot opt in an earlier request.
            snapshot.pop("preview_campaign", None)
            measurement = measure and commercial_analytics.available(settings)
            if measurement:
                snapshot["measurement_v1"] = True
            contact["privacy_recorded_at"] = now
            contact["privacy_notice_text"] = PRIVACY_TEXT
            connection.execute("INSERT INTO lead_requests VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (request_id, data.estimate_reference, kind, identity, key_hash, fingerprint, now,
                 now + settings.request_retention_seconds, revision,
                 previous[0] if kind == "manufacturing_quote" and previous else None,
                 canonical_json(contact), canonical_json(snapshot)))
            connection.execute("INSERT INTO request_idempotency VALUES (?,?,?,?)",
                               (data.estimate_reference, key_hash, request_id, fingerprint))
            if kind == "manufacturing_quote":
                connection.execute("INSERT INTO manufacturing_files VALUES (?,?,?,?,?)", (
                    request_id, original["sha256"], len(contents), now + settings.manufacturing_retention_seconds, contents))
            for target in ("email", "odoo"):
                connection.execute("INSERT INTO delivery_events (id,request_id,target,status) VALUES (?,?,?,?)",
                                   (uuid.uuid4().hex, request_id, target, "awaiting_integration"))
            connection.execute("COMMIT")
        except BaseException:
            connection.rollback()
            raise
    if measurement:
        commercial_analytics.record(settings, (f"{kind}_requested",), f"request:{request_id}", captured_campaign)
    return receipt(request_id)


def receipt(reference):
    return {"request_reference": reference, "status": "recorded",
            "message": "Your request has been saved. Email and CRM delivery are not active in this preview."}
