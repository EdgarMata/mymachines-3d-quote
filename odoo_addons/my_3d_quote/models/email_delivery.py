"""Authorize and enqueue one transactional notification in the native Odoo mail queue."""

from datetime import timedelta
import hashlib
import json

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, ValidationError

from .email_templates import TEMPLATE_VERSION, render_email
from .payload import InvalidPayload, SHA256, _mailbox, normalize, reference


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


class QuoteEmailInstallation(models.Model):
    _inherit = "my_3d_quote.installation"

    email_enabled = fields.Boolean(default=False)
    email_sender = fields.Char()
    email_reply_to = fields.Char()
    email_internal_recipient = fields.Char()
    email_customer_allowlist = fields.Text(help="One explicitly authorized private-validation mailbox per line.")
    email_server_id = fields.Many2one("ir.mail_server", ondelete="restrict")
    email_hourly_limit = fields.Integer(default=30)
    email_policy_reference = fields.Char(compute="_compute_email_policy_reference")

    @api.depends("email_sender", "email_reply_to", "email_internal_recipient", "email_customer_allowlist",
                 "email_server_id", "email_hourly_limit", "email_server_id.from_filter", "email_server_id.smtp_host",
                 "email_server_id.smtp_port", "email_server_id.smtp_encryption", "email_server_id.smtp_debug",
                 "email_server_id.active")
    def _compute_email_policy_reference(self):
        for installation in self:
            try:
                installation.email_policy_reference = digest(installation._email_profile())
            except InvalidPayload:
                installation.email_policy_reference = False

    def _email_profile(self):
        self.ensure_one()
        sender = _mailbox(self.email_sender)
        reply = _mailbox(self.email_reply_to)
        internal = _mailbox(self.email_internal_recipient)
        raw_allowlist = self.email_customer_allowlist or ""
        if len(raw_allowlist) > 8192 or not 1 <= self.email_hourly_limit <= 120:
            raise InvalidPayload
        allowed = sorted({_mailbox(line) for line in raw_allowlist.splitlines() if line.strip()})
        server = self.email_server_id
        if not (allowed and server and server.active and server.from_filter and not server.smtp_debug
                and server._match_from_filter(sender, server.from_filter)):
            raise InvalidPayload
        return [sender, reply, internal, allowed, server.id, self.email_hourly_limit,
                [server.smtp_host, server.smtp_port, server.smtp_encryption, server.from_filter], TEMPLATE_VERSION]

    @api.constrains("email_enabled", "email_sender", "email_reply_to", "email_internal_recipient",
                     "email_customer_allowlist", "email_server_id", "email_hourly_limit")
    def _check_quote_email_profile(self):
        for installation in self.filtered("email_enabled"):
            try:
                installation._email_profile()
            except InvalidPayload:
                raise ValidationError(_("Configure a scoped sender, mail server, authorized mailboxes and rate limit.")) from None

    @api.model
    def queue_quote_email(self, role, policy, payload):
        installation = self._authorized_installation(payload.get("installation_reference") if type(payload) is dict else None)
        try:
            if role not in ("customer", "internal"):
                raise InvalidPayload
            policy = reference(policy, SHA256)
            data = normalize(payload)
            if role == "internal" and data["kind"] != "manufacturing_quote":
                raise InvalidPayload
        except InvalidPayload:
            raise ValidationError(_("Invalid quote mail request.")) from None
        return installation._queue_quote_email(role, policy, data)

    @api.model
    def get_quote_email_status(self, installation_reference, role, request_reference):
        installation = self._authorized_installation(installation_reference)
        try:
            if role not in ("customer", "internal"):
                raise InvalidPayload
            request_reference = reference(request_reference)
        except InvalidPayload:
            raise ValidationError(_("Invalid quote mail reference.")) from None
        receipt = installation._email_receipt(role, request_reference)
        return receipt._result("already_processed") if receipt else {"status": "not_found"}

    def _email_receipt(self, role, ref):
        return self.env["my_3d_quote.email.receipt"].search([
            ("installation_id", "=", self.id), ("role", "=", role), ("request_reference", "=", ref),
        ], limit=1)

    def _queue_quote_email(self, role, policy, data):
        # Serialize first delivery and rate checks with the installation's existing lock.
        self.env.cr.execute("UPDATE my_3d_quote_installation SET active=active WHERE id=%s", [self.id])
        ref = data["request_reference"]
        fingerprint = digest([role, policy, data])
        previous = self._email_receipt(role, ref)
        if previous:
            if previous.fingerprint != fingerprint:
                return {"status": "conflict", "code": "request_payload_changed"}
            return previous._result("already_processed")
        try:
            profile = self._email_profile()
            if not self.email_enabled or policy != digest(profile):
                raise InvalidPayload
            sender, reply, internal, allowed, server, cap, _routing, _template_version = profile
            email = data["contact"]["email"]
            if email not in allowed:
                raise InvalidPayload
        except InvalidPayload:
            raise AccessError(_("Quote email delivery is unavailable for this request.")) from None
        ledger = self.env["my_3d_quote.email.receipt"]
        identity = hashlib.sha256(email.casefold().encode()).hexdigest()
        recent = [("installation_id", "=", self.id),
                  ("create_date", ">=", fields.Datetime.now() - timedelta(hours=1))]
        if ledger.search_count(recent, limit=cap) >= cap or ledger.search_count(
                recent + [("contact_identity", "=", identity)], limit=6) >= 6:
            return {"status": "rate_limited"}
        company = self.company_id
        crm_receipt = self._receipt(ref) if role == "internal" else None
        crm = crm_receipt.binding_id._destination() if crm_receipt and crm_receipt.payload == data else None
        subject, body = render_email(data, role, reply, crm.id if crm else None)
        message_id = digest([self.external_reference, role, ref])
        mail = self.env["mail.mail"].with_context(
            {"allowed_company_ids": [company.id], "tracking_disable": True, "mail_create_nosubscribe": True},
        ).with_company(company).create({
            "subject": subject, "body_html": body, "message_type": "email",
            "email_from": sender, "reply_to": reply, "email_to": internal if role == "internal" else email,
            "mail_server_id": server, "record_company_id": company.id, "record_alias_domain_id": company.alias_domain_id.id,
            "auto_delete": False, "state": "outgoing",
            "message_id": f"<quote-{message_id}@{sender.split('@')[1]}>",
        })
        return ledger.create({
            "installation_id": self.id, "role": role, "request_reference": ref,
            "fingerprint": fingerprint, "contact_identity": identity, "mail_id": mail.id,
        })._result("processed")


class QuoteEmailReceipt(models.Model):
    _name = "my_3d_quote.email.receipt"
    _description = "Quote Email Queue Receipt"

    installation_id = fields.Many2one("my_3d_quote.installation", required=True, index=True, ondelete="restrict")
    company_id = fields.Many2one(related="installation_id.company_id", store=True, index=True)
    role = fields.Selection([("customer", "Customer"), ("internal", "Internal")], required=True)
    request_reference = fields.Char(required=True)
    fingerprint = fields.Char(required=True)
    contact_identity = fields.Char(required=True)
    mail_id = fields.Many2one("mail.mail", index=True, ondelete="set null")

    _sql_constraints = [
        ("email_request_role_unique", "unique(installation_id, request_reference, role)",
         "Only one message per request and role can be queued."),
    ]

    def _result(self, status):
        return {"status": status, "request_reference": self.request_reference,
                "mail_state": self.mail_id.state or "unknown"}
