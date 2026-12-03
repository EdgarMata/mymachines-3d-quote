"""Private mail admission and role-specific delivery over the existing Odoo transport."""

from dataclasses import dataclass
import hashlib
import uuid

from app.services.delivery_outbox import DeliveryOutbox
from app.services.odoo_delivery import OdooRPC, REFERENCE, checked_email_response


EMAIL_TARGETS = ("email", "email_internal")
ROLES = {"email": "customer", "email_internal": "internal"}


@dataclass(frozen=True)
class EmailDestination:
    odoo: object
    policy: str

    @property
    def fingerprint(self):
        return hashlib.sha256(f"{self.odoo.fingerprint}:email:{self.policy}".encode()).hexdigest()

    @property
    def installation(self):
        return self.odoo.installation


class EmailRPC(OdooRPC):
    def __init__(self, destination, target, timeout, stop):
        super().__init__(destination.odoo, timeout, stop)
        self.policy = destination.policy
        self.role = ROLES[target]

    def send(self, payload):
        return self._call("queue_quote_email", [self.role, self.policy, payload], payload["request_reference"])

    def lookup(self, reference):
        return self._call("get_quote_email_status", [self.role, reference], reference)


class EmailOutbox(DeliveryOutbox):
    def __init__(self, store, destination, target="email"):
        super().__init__(store, destination, target)

    def _validate_receipt(self, receipt, reference):
        return checked_email_response(receipt, reference, lookup=False)

    def admit(self, event_id, now):
        """Approve one held request. Both mail roles are admitted in the same transaction."""
        if not REFERENCE.fullmatch(event_id):
            return False
        with self._write() as connection:
            row = connection.execute(
                "SELECT e.request_id,q.kind FROM delivery_events e JOIN lead_requests q ON q.id=e.request_id "
                "WHERE e.id=? AND e.target='email' AND e.status='awaiting_integration' "
                "AND e.attempts=0 AND e.prepared_payload IS NULL AND q.expires_at>?",
                (event_id, now),
            ).fetchone()
            if row is None:
                return False
            request, kind = row
            payload = self._prepare(connection, request, now)
            connection.execute(
                "UPDATE delivery_events SET prepared_payload=?,destination=?,next_attempt_at=?,updated_at=? WHERE id=?",
                (payload, self.destination.fingerprint, now, now, event_id),
            )
            if kind == "manufacturing_quote":
                connection.execute(
                    "INSERT INTO delivery_events(id,request_id,target,status,prepared_payload,destination,next_attempt_at,updated_at) "
                    "VALUES (?,?,'email_internal','awaiting_integration',?,?,?,?)",
                    (uuid.uuid4().hex, request, payload, self.destination.fingerprint, now, now),
                )
            return True

    def suppress(self, event_id, now):
        """Record a terminal operator decision for an unadmitted legacy event."""
        if not REFERENCE.fullmatch(event_id):
            return False
        with self._write() as connection:
            return connection.execute(
                "UPDATE delivery_events SET status='suppressed',updated_at=? WHERE id=? AND target='email' "
                "AND status='awaiting_integration' AND attempts=0 AND prepared_payload IS NULL",
                (now, event_id),
            ).rowcount == 1

    def held(self):
        with self.store.connect() as connection:
            return [dict(zip(("event_id", "request_reference", "kind", "expires_at"), row)) for row in connection.execute(
                "SELECT e.id,e.request_id,q.kind,q.expires_at FROM delivery_events e JOIN lead_requests q ON q.id=e.request_id "
                "WHERE e.target='email' AND e.status='awaiting_integration' AND e.prepared_payload IS NULL "
                "ORDER BY q.created_at,e.id LIMIT 50",
            )]
