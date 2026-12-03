from copy import deepcopy
from unittest.mock import patch

from odoo.exceptions import AccessError, ValidationError
from odoo.tests import TransactionCase

from .fixtures import destination, request


class TestQuoteEmail(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.first = destination(cls.env, "MailFirst")
        cls.second = destination(cls.env, "MailSecond")
        cls.service = cls.env["my_3d_quote.installation"].with_user(cls.first.integration_user_id)
        for installation, domain in ((cls.first, "first.example.test"), (cls.second, "second.example.test")):
            server = cls.env["ir.mail_server"].create({
                "name": domain, "smtp_host": "127.0.0.1", "smtp_port": 9, "from_filter": domain,
            })
            installation.write({
                "email_enabled": True, "email_server_id": server.id, "email_sender": f"quotes@{domain}",
                "email_reply_to": f"contact@{domain}", "email_internal_recipient": f"team@{domain}",
                "email_customer_allowlist": "Synthetic@example.test",
            })

    def queue(self, data, role="customer", policy=None):
        return self.service.queue_quote_email(role, policy or self.first.email_policy_reference, data)

    def test_customer_mail_queue_receipt_and_mime_sink(self):
        data = request(self.first.external_reference)
        data["contact"]["full_name"] = "<img src=x>"
        result = self.queue(data)
        self.assertEqual(result["mail_state"], "outgoing")
        receipt = self.first._email_receipt("customer", data["request_reference"])
        mail = receipt.mail_id
        self.assertEqual(mail.email_from, self.first.email_sender)
        self.assertEqual(mail.email_to, "Synthetic@example.test")
        self.assertEqual(mail.reply_to, self.first.email_reply_to)
        self.assertEqual(mail.mail_server_id, self.first.email_server_id)
        self.assertEqual(mail.record_company_id, self.first.company_id)
        self.assertIn("&lt;img src=x&gt;", mail.body_html)
        self.assertNotIn("<img", mail.body_html)
        self.assertFalse(mail.attachment_ids or mail.recipient_ids)
        self.assertFalse(self.first._receipt(data["request_reference"]))
        self.assertEqual(self.queue(data)["status"], "already_processed")
        changed = deepcopy(data)
        changed["estimate"]["price"] += 1
        self.assertEqual(self.queue(changed)["status"], "conflict")
        captured = []

        def capture(_, message, **kwargs):
            captured.append(message)
            return message["Message-ID"]

        transport = type(self.env["ir.mail_server"])
        with patch.object(transport, "connect", return_value=None), patch.object(transport, "send_email", capture):
            mail.send(raise_exception=True)
        self.assertEqual(len(captured), 1)
        self.assertEqual(captured[0].get_content_type(), "multipart/alternative")
        self.assertEqual([part.get_content_type() for part in captured[0].get_payload()], ["text/plain", "text/html"])
        self.assertEqual(captured[0]["Message-ID"], mail.message_id)
        self.assertIn("not a binding offer", mail.body_html)
        status = self.service.get_quote_email_status(self.first.external_reference, "customer", data["request_reference"])
        self.assertEqual(status["mail_state"], "sent")

    def test_manufacturing_roles_and_scope(self):
        data = request(self.first.external_reference, "manufacturing_quote")
        self.queue(data)
        self.assertEqual(self.service.get_quote_email_status(self.first.external_reference, "internal",
                                                             data["request_reference"]), {"status": "not_found"})
        self.service.receive_request(data)
        self.queue(data, "internal")
        customer = self.first._email_receipt("customer", data["request_reference"]).mail_id
        internal = self.first._email_receipt("internal", data["request_reference"]).mail_id
        self.assertNotEqual(customer.message_id, internal.message_id)
        self.assertEqual(customer.subject, "Manufacturing Quote Request Received")
        self.assertEqual(internal.subject, "New Manufacturing Quote Request")
        self.assertEqual(internal.email_to, self.first.email_internal_recipient)
        self.assertIn("CRM record", internal.body_html)
        self.assertNotIn("CRM record", customer.body_html)
        other = deepcopy(data)
        other["installation_reference"] = self.second.external_reference
        with self.assertRaises(AccessError):
            self.queue(other)
        with self.assertRaises(AccessError):
            self.service.get_quote_email_status(self.second.external_reference, "customer", data["request_reference"])
        self.service.with_user(self.second.integration_user_id).queue_quote_email(
            "customer", self.second.email_policy_reference, other)
        another = self.second._email_receipt("customer", data["request_reference"]).mail_id
        self.assertEqual(another.email_from, self.second.email_sender)
        self.assertEqual(another.mail_server_id, self.second.email_server_id)
        with self.assertRaises(AccessError):
            self.env["mail.mail"].with_user(self.first.integration_user_id).search([])

    def test_rejects_disabled_policy_headers_and_unapproved_recipient(self):
        data = request(self.first.external_reference)
        self.first.email_enabled = False
        with self.assertRaises(AccessError):
            self.queue(data)
        self.first.email_enabled = True
        with self.assertRaises(AccessError):
            self.queue(data, policy="0" * 64)
        with self.assertRaises(ValidationError):
            self.queue(data, "internal")
        data["contact"]["email"] = "Synthetic@example.test\r\nBcc: other@example.test"
        with self.assertRaises(ValidationError):
            self.queue(data)
        data["contact"]["email"] = "other@example.test"
        with self.assertRaises(AccessError):
            self.queue(data)
        self.assertFalse(self.first._email_receipt("customer", data["request_reference"]))

    def test_rate_limit_preserves_previously_accepted_receipt(self):
        self.first.email_hourly_limit = 1
        data = request(self.first.external_reference)
        self.queue(data)
        self.assertEqual(self.queue(request(self.first.external_reference)), {"status": "rate_limited"})
        self.assertEqual(self.queue(data)["status"], "already_processed")
