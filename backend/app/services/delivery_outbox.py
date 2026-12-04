"""Leased delivery events and recovery over the shared private SQLite store."""

from contextlib import contextmanager
from dataclasses import dataclass
import json
import random
import secrets

from app.services.odoo_delivery import REFERENCE, RpcFailure, checked_response, prepare_payload
from app.services import commercial_analytics
from app.services.private_sqlite import begin_immediate


PENDING = ("awaiting_integration", "retry", "leased")
REVIEW = ("permanent_failure", "manual_review")
STATUSES = (*PENDING, "delivered", *REVIEW)
RETRY_CODES = {"rpc_timeout", "rpc_unavailable", "invalid_response", "tls_verification"}
FAILURE_CODES = {
    *RETRY_CODES, "authorization", "validation", "invalid_source", "destination_changed",
    "lease_exhausted", "crm_record_unavailable", "request_payload_changed",
    "request_identity_changed", "estimate_payload_changed", "retry_exhausted",
}


@dataclass(frozen=True)
class Claim:
    event_id: str
    token: str
    request_id: str
    payload: str
    attempts: int
    cycle_attempt: int


class DeliveryOutbox:
    def __init__(self, store, destination, target="odoo"):
        self.target = target
        self.store = store
        self.destination = destination

    @contextmanager
    def _write(self):
        with self.store.connect() as connection:
            begin_immediate(connection)
            try:
                yield connection
                connection.commit()
            except BaseException:
                connection.rollback()
                raise

    def claim(self, now, lease_seconds, max_attempts):
        with self._write() as connection:
            row = connection.execute(
                "SELECT event.id,request_id,prepared_payload,destination,attempts,retry_start_attempt,status "
                "FROM delivery_events event JOIN lead_requests lead ON lead.id=event.request_id "
                "WHERE target=? AND (target='odoo' OR prepared_payload IS NOT NULL) AND "
                "((status IN ('awaiting_integration','retry') AND next_attempt_at<=?) "
                "OR (status='leased' AND lease_until<=?)) "
                "ORDER BY CASE status WHEN 'leased' THEN lease_until WHEN 'awaiting_integration' THEN lead.created_at "
                "ELSE next_attempt_at END,event.id LIMIT 1",
                (self.target, now, now),
            ).fetchone()
            if row is None:
                return None
            event_id, request_id, prepared, destination, attempts, start, status = row
            outcome = None
            # One extra lease may reconcile a crashed final send without resending it.
            if status == "leased" and attempts - start > max_attempts:
                outcome = "lease_exhausted"
            elif destination is not None and destination != self.destination.fingerprint:
                outcome = "destination_changed"
            elif prepared is None:
                try:
                    prepared = self._prepare(connection, request_id, now)
                except (ValueError, KeyError, TypeError, RecursionError, OverflowError):
                    outcome = "invalid_source"
            if outcome:
                connection.execute(
                    "UPDATE delivery_events SET status='manual_review', failure_code=?, "
                    "lease_token=NULL, lease_until=NULL, updated_at=? WHERE id=? AND target=?",
                    (outcome, now, event_id, self.target),
                )
                return None
            token = secrets.token_hex(16)
            connection.execute(
                "UPDATE delivery_events SET status='leased', attempts=attempts+1, "
                "lease_token=?, lease_until=?, prepared_payload=?, destination=?, updated_at=? "
                "WHERE id=? AND target=?",
                (token, now + lease_seconds, prepared, self.destination.fingerprint, now, event_id, self.target),
            )
            return Claim(event_id, token, request_id, prepared, attempts + 1, attempts + 1 - start)

    def _prepare(self, connection, request_id, now):
        source = connection.execute(
            "SELECT lead.estimate_reference,lead.kind,lead.configuration_revision,lead.contact_json,lead.snapshot_json,"
            "EXISTS (SELECT 1 FROM manufacturing_files file WHERE file.request_id=lead.id AND file.expires_at>?) "
            "FROM lead_requests lead WHERE lead.id=?", (now, request_id),
        ).fetchone()
        if source is None:
            raise ValueError("Missing delivery source.")
        return prepare_payload(request_id, *source[:-1], self.destination.installation, bool(source[-1]))

    def finish(self, claim, now, status, *, delay=0, code=None, receipt=None):
        if status not in {"delivered", "retry", *REVIEW} or (code is not None and code not in FAILURE_CODES):
            raise ValueError("Invalid delivery outcome.")
        if status == "delivered":
            try:
                receipt = self._validate_receipt(receipt, claim.request_id)
            except RpcFailure:
                raise ValueError("Invalid delivery receipt.") from None
            if receipt["status"] not in {"processed", "already_processed"}:
                raise ValueError("Delivery receipt does not acknowledge the request.")
        elif receipt is not None:
            raise ValueError("Only a successful delivery can have a receipt.")
        with self._write() as connection:
            updated = connection.execute(
                "UPDATE delivery_events SET status=?, next_attempt_at=?, failure_code=?, receipt=?, "
                "lease_token=NULL, lease_until=NULL, updated_at=? "
                "WHERE id=? AND target=? AND status='leased' AND lease_token=? AND lease_until>?",
                (status, now + delay, code, json.dumps(receipt, sort_keys=True) if receipt else None,
                 now, claim.event_id, self.target, claim.token, now),
            ).rowcount == 1

        if updated and receipt and commercial_analytics.available(self.store.settings):
            self._measure_delivery(claim, receipt)
        return updated

    def _measure_delivery(self, claim, receipt):
        try:
            with self.store.connect() as connection:
                row = connection.execute(
                    "SELECT json_extract(snapshot_json,'$.measurement_v1'), json_extract(contact_json,'$.attribution') "
                    "FROM lead_requests WHERE id=?", (claim.request_id,),
                ).fetchone()
            if row is None or row[0] != 1:
                return
            campaign = json.loads(row[1]) if row[1] else None
            if self.target == "odoo":
                event = f"crm_{receipt['crm_type']}_confirmed"
                identity = f"crm:{self.destination.fingerprint}:{receipt['crm_id']}"
            else:
                event = "email_accepted_by_odoo"
                identity = f"email:{self.target}:{claim.event_id}"
            commercial_analytics.record(self.store.settings, (event,), identity, campaign)
        except Exception:
            commercial_analytics.logger.warning("Commercial analytics storage is unavailable.")

    def _validate_receipt(self, receipt, reference):
        return checked_response(receipt, reference, lookup=False)

    def status(self, now):
        with self.store.connect() as connection:
            rows = connection.execute(
                "SELECT status,COUNT(*),COUNT(CASE WHEN status='retry' AND next_attempt_at<=? THEN 1 END),"
                "COUNT(CASE WHEN status='leased' AND lease_until<=? THEN 1 END),"
                "COUNT(CASE WHEN status='awaiting_integration' AND prepared_payload IS NULL THEN 1 END) "
                "FROM delivery_events WHERE target=? GROUP BY status", (now, now, self.target),
            ).fetchall()
        counts = {row[0]: row[1] for row in rows}
        outcome = {**{status: counts.get(status, 0) for status in STATUSES},
                   "retry_due": sum(row[2] for row in rows), "expired_leases": sum(row[3] for row in rows),
                   "pending": sum(counts.get(status, 0) for status in PENDING)}
        if self.target != "odoo":
            outcome["held"] = sum(row[4] for row in rows)
            outcome["pending"] -= outcome["held"]
            outcome["suppressed"] = counts.get("suppressed", 0)
        return outcome

    def review(self):
        with self.store.connect() as connection:
            rows = connection.execute(
                "SELECT id,status,attempts,failure_code FROM delivery_events "
                "WHERE target=? AND status IN ('manual_review','permanent_failure') ORDER BY updated_at,id LIMIT 50", (self.target,),
            ).fetchall()
        return [
            {"event_id": event_id if REFERENCE.fullmatch(event_id) else None,
             "state": state, "attempts": attempts, "code": code if code in FAILURE_CODES else None}
            for event_id, state, attempts, code in rows
        ]

    def replay(self, event_id, now):
        if not REFERENCE.fullmatch(event_id):
            return False
        with self._write() as connection:
            return connection.execute(
                "UPDATE delivery_events SET status='retry', retry_start_attempt=attempts, "
                "next_attempt_at=?, failure_code=NULL, updated_at=? WHERE id=? AND target=? "
                "AND status IN ('manual_review','permanent_failure') AND prepared_payload IS NOT NULL AND destination=?",
                (now, now, event_id, self.target, self.destination.fingerprint),
            ).rowcount == 1


def backoff(attempt, base, cap):
    maximum = min(cap, base * 2 ** min(attempt - 1, 20))
    return random.uniform(maximum / 2, maximum)
