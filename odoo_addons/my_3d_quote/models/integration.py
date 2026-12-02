"""Odoo CRM destination for versioned, authenticated commercial deliveries."""

import hashlib
from html import escape
import json
import uuid

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, ValidationError

from .payload import InvalidPayload, normalize, reference


INTEGRATION_GROUP = "my_3d_quote.group_integration"
CRM_CONTEXT = {
    "tracking_disable": True,
    "mail_create_nosubscribe": True,
    "mail_create_nolog": True,
}


class DestinationChanged(Exception):
    """Native CRM routing did not preserve the mapped destination."""


class QuoteInstallation(models.Model):
    _name = "my_3d_quote.installation"
    _description = "3D Quote Installation"
    _check_company_auto = True

    name = fields.Char(required=True)
    active = fields.Boolean(default=True)
    external_reference = fields.Char(required=True, copy=False, default=lambda self: uuid.uuid4().hex)
    company_id = fields.Many2one("res.company", required=True, index=True, ondelete="restrict")
    team_id = fields.Many2one("crm.team", required=True, check_company=True, ondelete="restrict")
    integration_user_id = fields.Many2one("res.users", required=True, copy=False, ondelete="restrict")

    _sql_constraints = [
        ("reference_unique", "unique(external_reference)", "The installation reference must be unique."),
        ("integration_user_unique", "unique(integration_user_id)", "Use one account per installation."),
    ]

    @api.constrains("external_reference", "company_id", "team_id", "integration_user_id", "active")
    def _check_mapping(self):
        for installation in self:
            try:
                reference(installation.external_reference)
            except InvalidPayload:
                raise ValidationError(_("Use a 32-character lowercase hexadecimal installation reference.")) from None
            if installation.active and not installation._valid_destination():
                raise ValidationError(_("Choose an active team in this company with both leads and pipeline enabled."))
            if installation.active and not installation._valid_user():
                raise ValidationError(_("Choose an active portal integration account restricted to this company."))

    def write(self, vals):
        if {"external_reference", "company_id", "team_id"}.intersection(vals):
            raise ValidationError(_("Create a new installation to change the reference, company or sales team."))
        return super().write(vals)

    def _valid_user(self):
        self.ensure_one()
        user = self.integration_user_id
        return (
            user.active and user.share and user.has_group("base.group_portal")
            and user.has_group(INTEGRATION_GROUP)
            and user.company_id == self.company_id and user.company_ids == self.company_id
        )

    def _valid_destination(self):
        self.ensure_one()
        team = self.team_id
        return team.active and team.company_id == self.company_id and team.use_leads and team.use_opportunities

    @api.model
    def _authorized_installation(self, external_reference):
        # Drop all caller defaults, company overrides, and mail flags before elevation.
        service = self.with_context({})
        if not service.env.user.has_group(INTEGRATION_GROUP) or not service.env.user.share:
            raise AccessError(_("The 3D Quote integration is unavailable for this account."))
        try:
            external_reference = reference(external_reference)
        except InvalidPayload:
            raise ValidationError(_("Invalid installation reference.")) from None
        installation = service.sudo().search([
            ("external_reference", "=", external_reference),
            ("integration_user_id", "=", service.env.uid),
        ], limit=1)
        if not installation or not installation._valid_user() or not installation._valid_destination():
            raise AccessError(_("The 3D Quote integration is unavailable for this account."))
        return installation

    @api.model
    def receive_request(self, payload):
        """Apply one v1 delivery. Authentication is provided by Odoo's object RPC."""
        external_ref = payload.get("installation_reference") if type(payload) is dict else None
        installation = self._authorized_installation(external_ref)
        try:
            data = normalize(payload)
        except InvalidPayload:
            raise ValidationError(_("Invalid 3D Quote request payload.")) from None
        return installation._receive(data)

    @api.model
    def get_request_status(self, installation_reference, request_reference):
        """Return the receipt status for one explicitly identified delivery."""
        installation = self._authorized_installation(installation_reference)
        try:
            request_reference = reference(request_reference)
        except InvalidPayload:
            raise ValidationError(_("Invalid commercial request reference.")) from None
        receipt = installation._receipt(request_reference)
        return receipt._result("already_processed") if receipt else {"status": "not_found"}

    def _receipt(self, request_reference):
        return self.env["my_3d_quote.receipt"].search([
            ("installation_id", "=", self.id), ("request_reference", "=", request_reference),
        ], limit=1)

    def _receive(self, data):
        # A real row update serializes this installation even before its first receipt.
        # At Odoo's REPEATABLE READ isolation a stale concurrent writer is retried
        # by the object RPC service in a fresh transaction. Keep that exception intact.
        self.env.cr.execute(
            "UPDATE my_3d_quote_installation SET active = active WHERE id = %s",
            (self.id,),
        )
        receipt = self._receipt(data["request_reference"])
        if receipt:
            if receipt.payload != data:
                return {"status": "conflict", "code": "request_payload_changed"}
            return receipt._result("already_processed")

        # Use the same estimate/contact scope as the source, with no partner lookup.
        identity = hashlib.sha256(data["contact"]["email"].casefold().encode()).hexdigest()
        bindings = self.env["my_3d_quote.binding"]
        binding = bindings.search([
            ("installation_id", "=", self.id),
            ("estimate_reference", "=", data["estimate_reference"]),
            ("contact_identity", "=", identity),
        ], limit=1)
        if binding:
            if data["kind"] in binding.receipt_ids.mapped("kind"):
                return {"status": "conflict", "code": "request_identity_changed"}
            if any(previous.payload["estimate"] != data["estimate"] for previous in binding.receipt_ids):
                return {"status": "conflict", "code": "estimate_payload_changed"}
            lead = binding._destination()
            if not lead or not lead.active:
                return {"status": "needs_review", "code": "crm_record_unavailable"}
            if data["kind"] == "manufacturing_quote" and lead.type == "lead":
                try:
                    with self.env.cr.savepoint():
                        self._promote(lead)
                except DestinationChanged:
                    return {"status": "needs_review", "code": "crm_record_unavailable"}
        else:
            lead = self._create_crm_record(data)
            binding = bindings.create({
                "installation_id": self.id,
                "estimate_reference": data["estimate_reference"],
                "contact_identity": identity,
                "lead_id": lead.id,
            })
        return self.env["my_3d_quote.receipt"].create({
            "installation_id": self.id,
            "binding_id": binding.id,
            "request_reference": data["request_reference"],
            "kind": data["kind"],
            "payload": data,
        })._result("processed")

    def _promote(self, lead):
        lead = lead.with_context(CRM_CONTEXT, allowed_company_ids=[self.company_id.id])
        previous_stage = lead.stage_id
        # Native CRM can recompute the team when type changes for an assigned user.
        lead.write({"type": "opportunity", "team_id": self.team_id.id})
        # CRM automation reads the old values of deferred fields on recompute.
        # Flush this lead before the savepoint falls back to the Portal RPC context.
        lead.flush_recordset()
        if (lead.type != "opportunity" or lead.team_id != self.team_id or lead.company_id != self.company_id
                or (previous_stage and lead.stage_id != previous_stage)):
            raise DestinationChanged

    def _create_crm_record(self, data):
        contact = data["contact"]
        manufacturing = data["kind"] == "manufacturing_quote"
        subject = _("3D printing request") if manufacturing else _("3D printing estimate")
        values = {
            "name": f"{subject} [{data['estimate_reference'][:8]}]",
            "type": "opportunity" if manufacturing else "lead",
            "company_id": self.company_id.id,
            "team_id": self.team_id.id,
            "user_id": False,
            "partner_id": False,
            "contact_name": contact["full_name"] or False,
            "email_from": contact["email"],
            "partner_name": contact.get("company") or False,
            "phone": contact.get("phone") or False,
        }
        if contact.get("additional_requirements"):
            values["description"] = "<pre>" + escape(contact["additional_requirements"]) + "</pre>"
        # Link existing exact UTM names only. Keep submitted labels in the receipt.
        for key in ("source", "medium", "campaign"):
            label = contact["attribution"].get(f"utm_{key}")
            if label:
                matches = self.env[f"utm.{key}"].search([("name", "=", label)], limit=2)
                if len(matches) == 1:
                    values[f"{key}_id"] = matches.id

        # Elevation originates only in the authenticated mapping. Never use a
        # caller-selected model, record, field, routing value or context here.
        lead = self.env["crm.lead"].with_context(
            CRM_CONTEXT, allowed_company_ids=[self.company_id.id],
        ).create(values)
        lead.flush_recordset(["type", "team_id", "company_id", "partner_id"])
        if (lead.type != values["type"] or lead.team_id != self.team_id
                or lead.company_id != self.company_id or lead.partner_id):
            raise ValidationError(_("CRM did not preserve the configured 3D Quote destination."))
        return lead


class QuoteBinding(models.Model):
    _name = "my_3d_quote.binding"
    _description = "3D Quote CRM Binding"
    _rec_name = "estimate_reference"

    installation_id = fields.Many2one("my_3d_quote.installation", required=True, ondelete="restrict")
    company_id = fields.Many2one(related="installation_id.company_id", store=True, index=True)
    estimate_reference = fields.Char(required=True)
    contact_identity = fields.Char(required=True)
    lead_id = fields.Many2one("crm.lead", ondelete="set null", string="CRM Record")
    receipt_ids = fields.One2many("my_3d_quote.receipt", "binding_id")

    _sql_constraints = [
        ("estimate_contact_unique", "unique(installation_id, estimate_reference, contact_identity)",
         "An installation already has a CRM record for this estimate and contact."),
        ("lead_unique", "unique(lead_id)", "A CRM record can belong to only one estimate binding."),
    ]

    def _destination(self):
        self.ensure_one()
        lead = self.lead_id
        installation = self.installation_id
        if lead and lead.company_id == installation.company_id and lead.team_id == installation.team_id:
            return lead
        return self.env["crm.lead"]


class QuoteReceipt(models.Model):
    _name = "my_3d_quote.receipt"
    _description = "3D Quote Delivery Receipt"
    _rec_name = "request_reference"
    _order = "id desc"

    installation_id = fields.Many2one("my_3d_quote.installation", required=True, ondelete="restrict")
    company_id = fields.Many2one(related="installation_id.company_id", store=True, index=True)
    binding_id = fields.Many2one("my_3d_quote.binding", required=True, ondelete="restrict")
    request_reference = fields.Char(required=True)
    kind = fields.Selection(
        [("email_estimate", "Email Estimate"), ("manufacturing_quote", "Manufacturing Quote")],
        required=True,
    )
    payload = fields.Json(required=True)
    payload_display = fields.Text(compute="_compute_payload_display")

    _sql_constraints = [
        ("request_unique", "unique(installation_id, request_reference)",
         "This installation already received this request reference."),
        ("kind_unique", "unique(binding_id, kind)", "This estimate contact already has a request of this type."),
    ]

    @api.depends("payload")
    def _compute_payload_display(self):
        for receipt in self:
            receipt.payload_display = json.dumps(receipt.payload, indent=2, sort_keys=True) if receipt.payload else ""

    def _result(self, status):
        lead = self.binding_id._destination()
        if not lead:
            return {"status": "needs_review", "code": "crm_record_unavailable"}
        return {"status": status, "request_reference": self.request_reference, "crm_id": lead.id, "crm_type": lead.type}
