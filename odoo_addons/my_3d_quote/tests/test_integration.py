from base64 import b64encode
from copy import deepcopy
from hashlib import sha256

from odoo import Command
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import TransactionCase

from .fixtures import destination, request


class TestQuoteIntegration(TransactionCase):
    stl = b"solid synthetic\nendsolid synthetic\n"
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.first = destination(cls.env, "First")
        cls.second = destination(cls.env, "Second")
        cls.service = cls.env["my_3d_quote.installation"].with_user(cls.first.integration_user_id)

    def _email(self):
        return request(self.first.external_reference)

    def _manufacturing(self, email=None):
        return request(self.first.external_reference, "manufacturing_quote", email and email["estimate_reference"])

    def _stage(self, payload):
        reference = payload["request_reference"]
        payload["manufacturing_file_reference"] = reference
        original = {"sha256": sha256(self.stl).hexdigest(), "size_bytes": len(self.stl)}
        payload["estimate"]["original_stl"] = original
        result = self.service.upload_manufacturing_chunk(
            self.first.external_reference, reference, original["sha256"],
            len(self.stl), 0, b64encode(self.stl).decode("ascii"),
        )
        self.assertEqual(result["status"], "complete")

    def test_lead_and_authoritative_receipt(self):
        email = self._email()
        source = self.env["utm.source"].create({"name": "Synthetic source"})
        email["contact"]["attribution"] = {"utm_source": source.name, "utm_campaign": "Unknown campaign"}
        stages = self.env["crm.stage"].search([]).ids
        campaign_count = self.env["utm.campaign"].search_count([])
        result = self.service.receive_request(email)
        self.assertEqual((result["status"], result["crm_type"]), ("processed", "lead"))
        lead = self.env["crm.lead"].browse(result["crm_id"])
        self.assertEqual((lead.company_id, lead.team_id), (self.first.company_id, self.first.team_id))
        self.assertEqual((lead.email_from, lead.source_id), ("Synthetic@example.test", source))
        self.assertFalse(lead.partner_id or lead.user_id or lead.message_follower_ids)
        receipt = self.first._receipt(email["request_reference"])
        self.assertEqual(receipt.payload["estimate"]["price"], 13.50)
        self.assertEqual(receipt.payload["contact"]["attribution"]["utm_campaign"], "Unknown campaign")
        self.assertEqual(self.env["utm.campaign"].search_count([]), campaign_count)
        self.assertEqual(self.env["crm.stage"].search([]).ids, stages)
        self.assertEqual(self.service.get_request_status(self.first.external_reference, email["request_reference"])["crm_id"],
                         lead.id)

    def test_manufacturing_first_and_late_email(self):
        email = self._email()
        manufacturing = self._manufacturing(email)
        self._stage(manufacturing)
        email["estimate"]["original_stl"] = manufacturing["estimate"]["original_stl"]
        opportunity = self.service.receive_request(manufacturing)
        late_email = self.service.receive_request(email)
        self.assertEqual(opportunity["crm_type"], "opportunity")
        self.assertEqual((late_email["crm_id"], late_email["crm_type"]), (opportunity["crm_id"], "opportunity"))
        lead = self.env["crm.lead"].browse(opportunity["crm_id"])
        self.assertIn("&lt;script&gt;", lead.description)
        self.assertNotIn("<script>", lead.description)
        self.assertFalse(lead.partner_id)
        receipt = self.first._receipt(manufacturing["request_reference"])
        self.assertEqual(receipt.payload["original_filename"], "box.stl")
        self.assertEqual(receipt.payload["manufacturing_file_reference"], manufacturing["request_reference"])
        attachments = self.env["ir.attachment"].search([("res_model", "=", "crm.lead"), ("res_id", "=", lead.id)])
        self.assertEqual(len(attachments), 1)
        self.assertEqual((attachments.name, attachments.raw), ("box.stl", self.stl))
        self.assertFalse(self.first._upload(manufacturing["request_reference"]))
        attachments.unlink()  # The existing downstream automation can remove a transferred file.
        self.assertEqual(self.service.receive_request(manufacturing)["status"], "already_processed")
        self.assertFalse(lead.quote_stl_attachment_ids)

    def test_promotion_preserves_sales_edits_and_shared_contact(self):
        email = self._email()
        result = self.service.receive_request(email)
        lead = self.env["crm.lead"].browse(result["crm_id"])
        stage = self.env["crm.stage"].create({"name": "Manual test stage", "team_id": self.first.team_id.id})
        partner = self.env["res.partner"].create({
            "name": "Existing shared contact", "email": email["contact"]["email"], "phone": "operator value",
            "company_id": False,
        })
        salesperson = self.env["res.users"].with_context(no_reset_password=True).create({
            "name": "Synthetic Salesperson", "login": "salesperson@example.test",
            "company_id": self.first.company_id.id,
            "company_ids": [Command.set(self.first.company_id.ids)],
            "groups_id": [Command.set([self.env.ref("sales_team.group_sale_salesman").id])],
        })
        self.env["crm.team"].create({
            "name": "Salesperson's usual team", "company_id": self.first.company_id.id, "user_id": salesperson.id,
        })
        lead.write({
            "partner_id": partner.id, "stage_id": stage.id, "description": "Manual notes",
            "user_id": salesperson.id, "team_id": self.first.team_id.id,
        })
        notes = lead.description
        promoted = self.service.receive_request(self._manufacturing(email))
        self.assertEqual((promoted["crm_id"], promoted["crm_type"]), (lead.id, "opportunity"))
        self.assertEqual((lead.partner_id, lead.stage_id, lead.description), (partner, stage, notes))
        self.assertEqual((lead.team_id, lead.user_id), (self.first.team_id, salesperson))
        self.assertEqual((partner.name, partner.phone), ("Existing shared contact", "operator value"))

    def test_replays_conflicts_and_distinct_estimates(self):
        email = self._email()
        lead = self.service.receive_request(email)
        self.assertEqual(self.service.receive_request(email)["status"], "already_processed")
        changed = deepcopy(email)
        changed["estimate"]["price"] = 20
        self.assertEqual(self.service.receive_request(changed)["code"], "request_payload_changed")
        changed["request_reference"] = "0" * 32
        self.assertEqual(self.service.receive_request(changed)["code"], "request_identity_changed")
        changed = self._manufacturing(email)
        changed["estimate"]["price"] = 20
        self.assertEqual(self.service.receive_request(changed)["code"], "estimate_payload_changed")
        self.assertEqual(self.service.get_request_status(self.first.external_reference, "1" * 32), {"status": "not_found"})
        self.assertNotEqual(self.service.receive_request(self._email())["crm_id"], lead["crm_id"])
        other_contact = request(self.first.external_reference, estimate=email["estimate_reference"])
        other_contact["contact"]["email"] = "other@example.test"
        self.assertNotEqual(self.service.receive_request(other_contact)["crm_id"], lead["crm_id"])

    def test_invalid_payloads_create_no_receipts(self):
        for key, value in (("schema_version", True), ("company_id", self.second.company_id.id),
                           ("original_filename", "../../box.stl"), ("manufacturing_file_reference", "c" * 32),
                           ("estimate", {}), ("contact", [])):
            with self.subTest(key=key):
                email = self._email()
                email[key] = value
                with self.assertRaises(ValidationError):
                    self.service.receive_request(email)
                self.assertFalse(self.first._receipt(email["request_reference"]))
        for key, value in (("price", float("nan")), ("rotation_degrees", {"x": 0, "y": 0, "z": True}),
                           ("quantity", -1), ("material", "PLA\0")):
            email = self._email()
            email["estimate"][key] = value
            with self.assertRaises(ValidationError):
                self.service.receive_request(email)

    def test_access_and_context_cannot_change_routing(self):
        email = self._email()
        contact = self.env["res.partner"].create({"name": "Other shared contact", "company_id": False})
        with self.assertRaises(AccessError):
            self.service.receive_request(request(self.second.external_reference))
        with self.assertRaises(AccessError):
            self.service.get_request_status(self.second.external_reference, email["request_reference"])
        with self.assertRaises(AccessError):
            self.env["my_3d_quote.installation"].with_user(self.env.ref("base.user_admin")).receive_request(email)
        result = self.service.with_context(
            allowed_company_ids=[self.second.company_id.id], default_team_id=self.second.team_id.id,
            default_partner_id=contact.id,
        ).receive_request(email)
        lead = self.env["crm.lead"].browse(result["crm_id"])
        self.assertFalse(lead.partner_id)
        self.assertEqual(lead.team_id, self.first.team_id)
        technical_user = self.first.integration_user_id
        for model in ("my_3d_quote.installation", "my_3d_quote.binding", "my_3d_quote.receipt", "crm.lead"):
            with self.subTest(model=model), self.assertRaises(AccessError):
                self.env[model].with_user(technical_user).search([])
        self.assertFalse(self.env["res.partner"].with_user(technical_user).search([("id", "=", contact.id)]))

    def test_same_estimate_is_independent_between_installations(self):
        email = self._email()
        unrelated = self.env["crm.lead"].create({
            "name": "Unrelated opportunity", "type": "opportunity",
            "company_id": self.second.company_id.id, "team_id": self.second.team_id.id,
            "user_id": False, "email_from": email["contact"]["email"],
        })
        baseline = (unrelated.name, unrelated.stage_id, unrelated.team_id, unrelated.write_date)
        first = self.service.receive_request(email)
        email["installation_reference"] = self.second.external_reference
        second = self.service.with_user(self.second.integration_user_id).receive_request(email)
        self.assertNotEqual(first["crm_id"], second["crm_id"])
        self.assertNotIn(unrelated.id, (first["crm_id"], second["crm_id"]))
        self.assertEqual((unrelated.name, unrelated.stage_id, unrelated.team_id, unrelated.write_date), baseline)
        self.assertEqual(self.env["crm.lead"].browse(second["crm_id"]).company_id, self.second.company_id)

    def test_deleted_crm_record_is_not_recreated(self):
        email = self._email()
        result = self.service.receive_request(email)
        self.env["crm.lead"].browse(result["crm_id"]).unlink()
        expected = {"status": "needs_review", "code": "crm_record_unavailable"}
        self.assertEqual(self.service.receive_request(email), expected)
        self.assertEqual(self.service.receive_request(self._manufacturing(email)), expected)
        self.assertEqual(self.service.get_request_status(self.first.external_reference, email["request_reference"]), expected)

    def test_manual_move_and_disabled_destination(self):
        email = self._email()
        result = self.service.receive_request(email)
        other_team = self.env["crm.team"].create({"name": "Unrelated team", "company_id": self.first.company_id.id})
        lead = self.env["crm.lead"].browse(result["crm_id"])
        lead.team_id = other_team
        expected = {"status": "needs_review", "code": "crm_record_unavailable"}
        self.assertEqual(self.service.receive_request(self._manufacturing(email)), expected)
        self.assertEqual(self.service.get_request_status(self.first.external_reference, email["request_reference"]), expected)
        self.assertEqual(lead.type, "lead")
        self.first.team_id.use_leads = False
        with self.assertRaises(AccessError):
            self.service.receive_request(self._email())
        self.first.team_id.use_leads = True
        self.first.active = False
        with self.assertRaises(AccessError):
            self.service.receive_request(self._email())
