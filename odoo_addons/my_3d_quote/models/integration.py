"""Odoo CRM destination for versioned, authenticated commercial deliveries."""

import base64
import binascii
import hashlib
from html import escape
import json
import uuid

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, ValidationError

from .payload import InvalidPayload, SHA256, _integer, normalize, reference


INTEGRATION_GROUP = "my_3d_quote.group_integration"
MAX_STL_BYTES = 50 * 1024 * 1024
MAX_STAGED_BYTES = 256 * 1024 * 1024
MAX_STAGED_UPLOADS = 32
MAX_CHUNK_BYTES = 128 * 1024
MAX_CHUNK_B64 = ((MAX_CHUNK_BYTES + 2) // 3) * 4
STALE_UPLOAD_HOURS = 24
DEFAULT_STL_FILENAME = "model.stl"
CRM_CONTEXT = {
    "tracking_disable": True,
    "mail_create_nosubscribe": True,
    "mail_create_nolog": True,
}


class CrmLead(models.Model):
    _inherit = "crm.lead"

    # ORM inverse assigns res_id before the create automation processes the lead.
    quote_stl_attachment_ids = fields.One2many(
        "ir.attachment", "res_id", domain=[("res_model", "=", "crm.lead")],
        groups="base.group_system", copy=False,
    )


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
    def upload_manufacturing_chunk(self, installation_reference, request_reference,
                                   sha256, total_size, offset, chunk_b64):
        """Stage one bounded, authenticated original STL chunk before CRM creation."""
        installation = self._authorized_installation(installation_reference)
        try:
            request_reference = reference(request_reference)
            sha256 = reference(sha256, SHA256)
            total_size = _integer(total_size, minimum=1, maximum=MAX_STL_BYTES)
            offset = _integer(offset, minimum=0, maximum=total_size - 1)
            if (type(chunk_b64) is not str or not 1 <= len(chunk_b64) <= MAX_CHUNK_B64
                    or not chunk_b64.isascii()):
                raise InvalidPayload
            try:
                raw = base64.b64decode(chunk_b64.encode("ascii"), validate=True)
            except (ValueError, binascii.Error):
                raise InvalidPayload from None
            if offset % MAX_CHUNK_BYTES or len(raw) != min(MAX_CHUNK_BYTES, total_size - offset):
                raise InvalidPayload
        except InvalidPayload:
            raise ValidationError(_("Invalid 3D Quote manufacturing upload chunk.")) from None
        return installation._stage_chunk(request_reference, sha256, total_size, offset, raw, chunk_b64)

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

    def _upload(self, request_reference):
        return self.env["my_3d_quote.upload"].search([
            ("installation_id", "=", self.id), ("request_reference", "=", request_reference),
        ], limit=1)

    def _stage_chunk(self, request_reference, sha256, total_size, offset, raw, chunk_b64):
        self.env.cr.execute(
            "UPDATE my_3d_quote_installation SET active = active WHERE id = %s",
            (self.id,),
        )
        if self._receipt(request_reference):
            stale = self._upload(request_reference)
            if stale:
                stale.unlink()
            return {"status": "already_processed", "request_reference": request_reference, "received_bytes": total_size}

        upload = self._upload(request_reference)
        if not upload:
            if offset != 0:
                raise ValidationError(_("Manufacturing upload must start at byte zero."))
            cutoff = fields.Datetime.subtract(fields.Datetime.now(), hours=STALE_UPLOAD_HOURS)
            abandoned = self.env["my_3d_quote.upload"].search([
                ("installation_id", "=", self.id), ("write_date", "<", cutoff),
            ], order="write_date asc", limit=10)
            if abandoned:
                abandoned.unlink()
            staging = self.env["my_3d_quote.upload"]
            count, reserved = staging._read_group(
                [("installation_id", "=", self.id)], [], ["__count", "size_bytes:sum"],
            )[0]
            if count >= MAX_STAGED_UPLOADS or (reserved or 0) + total_size > MAX_STAGED_BYTES:
                return {"status": "busy", "code": "staging_capacity"}
            upload = self.env["my_3d_quote.upload"].create({
                "installation_id": self.id,
                "request_reference": request_reference,
                "sha256": sha256,
                "size_bytes": total_size,
                "received_bytes": 0,
            })
        else:
            if (upload.sha256, upload.size_bytes) != (sha256, total_size):
                return {"status": "conflict", "code": "request_payload_changed"}
            if offset < upload.received_bytes:
                status = "complete" if upload.received_bytes == total_size else "staging"
                return {"status": status, "request_reference": request_reference,
                        "received_bytes": upload.received_bytes}
            if offset > upload.received_bytes:
                raise ValidationError(_("Out-of-order manufacturing upload chunk."))

        self.env["my_3d_quote.upload.chunk"].create({
            "upload_id": upload.id,
            "chunk_offset": offset,
            "size_bytes": len(raw),
            "payload": chunk_b64.encode("ascii"),
        })
        upload.received_bytes = offset + len(raw)
        if upload.received_bytes == total_size:
            if upload._assemble_verified_bytes() is None:
                upload.unlink()
                return {"status": "corrupt", "code": "sha256_mismatch"}
            return {"status": "complete", "request_reference": request_reference, "received_bytes": total_size}
        return {"status": "staging", "request_reference": request_reference, "received_bytes": upload.received_bytes}

    def _verified_manufacturing_upload(self, data):
        file_ref = data.get("manufacturing_file_reference")
        if not file_ref:
            return self.env["my_3d_quote.upload"], None
        original = data["estimate"]["original_stl"]
        expected_sha256, expected_size = original["sha256"], original["size_bytes"]
        upload = self._upload(file_ref)
        if (not upload or (upload.sha256, upload.size_bytes, upload.received_bytes)
                != (expected_sha256, expected_size, expected_size)):
            raise ValidationError(_("Verified manufacturing STL upload is required before CRM delivery."))
        raw = upload._assemble_verified_bytes()
        if raw is None:
            raise ValidationError(_("Manufacturing STL failed integrity verification."))
        return upload, raw

    def _crm_attachment_values(self, data, raw):
        return {
            "name": data.get("original_filename") or DEFAULT_STL_FILENAME,
            "raw": raw,
            "type": "binary",
            "mimetype": "model/stl",
            "company_id": self.company_id.id,
            "res_model": "crm.lead",
        }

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
            stale = self._upload(data["request_reference"])
            if stale:
                stale.unlink()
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
            upload, raw_stl = self._verified_manufacturing_upload(data)
            try:
                with self.env.cr.savepoint():
                    if raw_stl is not None:
                        self.env["ir.attachment"].with_context(
                            CRM_CONTEXT, allowed_company_ids=[self.company_id.id],
                        ).create({**self._crm_attachment_values(data, raw_stl), "res_id": lead.id})
                    if data["kind"] == "manufacturing_quote" and lead.type == "lead":
                        self._promote(lead)
            except DestinationChanged:
                return {"status": "needs_review", "code": "crm_record_unavailable"}
            if raw_stl is not None:
                upload.unlink()
        else:
            upload, raw_stl = self._verified_manufacturing_upload(data)
            lead = self._create_crm_record(data, raw_stl)
            if raw_stl is not None:
                upload.unlink()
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

    def _create_crm_record(self, data, raw_stl=None):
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
        if raw_stl is not None:
            values["quote_stl_attachment_ids"] = [
                fields.Command.create(self._crm_attachment_values(data, raw_stl)),
            ]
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


class QuoteUpload(models.Model):
    _name = "my_3d_quote.upload"
    _description = "3D Quote Staged Manufacturing Upload"
    _rec_name = "request_reference"

    installation_id = fields.Many2one("my_3d_quote.installation", required=True, ondelete="cascade", index=True)
    company_id = fields.Many2one(related="installation_id.company_id", store=True, index=True)
    request_reference = fields.Char(required=True)
    sha256 = fields.Char(required=True)
    size_bytes = fields.Integer(required=True)
    received_bytes = fields.Integer(required=True, default=0)
    chunk_ids = fields.One2many("my_3d_quote.upload.chunk", "upload_id")

    _sql_constraints = [
        ("upload_request_unique", "unique(installation_id, request_reference)",
         "This installation already has a staged upload for this request reference."),
    ]

    def _assemble_verified_bytes(self):
        self.ensure_one()
        if self.size_bytes <= 0 or self.size_bytes > MAX_STL_BYTES or self.received_bytes != self.size_bytes:
            return None
        buffer = bytearray(self.size_bytes)
        digest = hashlib.sha256()
        cursor = 0
        chunks = self.env["my_3d_quote.upload.chunk"].with_context(prefetch_fields=False)
        for chunk_id in self.chunk_ids.ids:
            chunk = chunks.browse(chunk_id)
            payload = chunk.payload
            chunk.invalidate_recordset(["payload"], flush=False)
            if chunk.chunk_offset != cursor or not payload:
                return None
            try:
                piece = base64.b64decode(payload, validate=True)
            except (ValueError, binascii.Error):
                return None
            if len(piece) != chunk.size_bytes or cursor + len(piece) > self.size_bytes:
                return None
            buffer[cursor:cursor + len(piece)] = piece
            digest.update(piece)
            cursor += len(piece)
        if cursor != self.size_bytes or digest.hexdigest() != self.sha256:
            return None
        return bytes(buffer)


class QuoteUploadChunk(models.Model):
    _name = "my_3d_quote.upload.chunk"
    _description = "3D Quote Staged Manufacturing Upload Chunk"
    _order = "chunk_offset asc"

    upload_id = fields.Many2one("my_3d_quote.upload", required=True, ondelete="cascade", index=True)
    company_id = fields.Many2one(related="upload_id.company_id", store=True, index=True)
    chunk_offset = fields.Integer(required=True)
    size_bytes = fields.Integer(required=True)
    payload = fields.Binary(required=True, attachment=False)

    _sql_constraints = [
        ("upload_chunk_offset_unique", "unique(upload_id, chunk_offset)",
         "Duplicate chunk offset for staged manufacturing upload."),
    ]
