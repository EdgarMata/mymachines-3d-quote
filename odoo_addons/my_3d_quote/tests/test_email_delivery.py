from copy import deepcopy
from unittest.mock import patch

from odoo.exceptions import AccessError, ValidationError
from odoo.tests import TransactionCase

from ..models import email_delivery, email_templates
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

    def capture_messages(self, mails):
        captured = []

        def capture(_, message, **kwargs):
            captured.append(message)
            return message["Message-ID"]

        transport = type(self.env["ir.mail_server"])
        with patch.object(transport, "connect", return_value=None), patch.object(transport, "send_email", capture):
            mails.send(raise_exception=True)
        self.assertEqual(len(captured), len(mails))
        for message in captured:
            self.assertEqual(message.get_content_type(), "multipart/alternative")
            self.assertEqual([part.get_content_type() for part in message.get_payload()], ["text/plain", "text/html"])
        return captured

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
        message, = self.capture_messages(mail)
        self.assertEqual(message["Message-ID"], mail.message_id)
        plain, html = message.get_payload()
        self.assertIn("Estimated printing time", plain.get_payload(decode=True).decode("utf-8"))
        self.assertIn("Simply works.", html.get_payload(decode=True).decode("utf-8"))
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
        messages = {message["Subject"]: message for message in self.capture_messages(customer | internal)}
        for subject in ("Manufacturing Quote Request Received", "New Manufacturing Quote Request"):
            plain, html = (part.get_payload(decode=True).decode("utf-8") for part in messages[subject].get_payload())
            self.assertIn(data["request_reference"], plain)
            self.assertIn(data["estimate_reference"], plain)
            self.assertIn("Technical specifications", html)
            if subject.startswith("New"):
                self.assertIn("<script>Plain text</script>", plain)
                self.assertIn("&lt;script&gt;Plain text&lt;/script&gt;", html)
            else:
                self.assertNotIn("Plain text", plain)
                self.assertNotIn("CRM record", html)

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

    def test_template_policy_rotation_preserves_existing_receipt(self):
        data = request(self.first.external_reference)
        current_policy = self.first.email_policy_reference
        with patch.object(email_delivery, "TEMPLATE_VERSION", 1):
            self.first.invalidate_recordset(["email_policy_reference"])
            previous_policy = self.first.email_policy_reference
            self.assertNotEqual(previous_policy, current_policy)
            self.queue(data, policy=previous_policy)
        self.first.invalidate_recordset(["email_policy_reference"])
        self.assertEqual(self.first.email_policy_reference, current_policy)
        receipt = self.first._email_receipt("customer", data["request_reference"])
        before = (receipt.id, receipt.fingerprint, receipt.mail_id.id, receipt.mail_id.message_id, receipt.mail_id.body_html)
        lookup = self.service.get_quote_email_status(self.first.external_reference, "customer", data["request_reference"])
        self.assertEqual(self.queue(data, policy=previous_policy), lookup)
        self.assertEqual(self.queue(data), {"status": "conflict", "code": "request_payload_changed"})
        self.assertEqual((receipt.id, receipt.fingerprint, receipt.mail_id.id, receipt.mail_id.message_id,
                          receipt.mail_id.body_html), before)
        new_data = request(self.first.external_reference)
        with self.assertRaises(AccessError):
            self.queue(new_data, policy=previous_policy)
        self.assertEqual(self.queue(new_data)["status"], "processed")

    def test_rendered_formatting_and_optional_fields(self):
        data = request(self.first.external_reference)
        data["contact"].pop("full_name")
        data["estimate"].update(quantity=1, price=10, print_time_seconds=493)
        data["estimate"]["dimensions_mm"]["x"] = 20.125
        _, html = email_templates.render_email(data, "customer", "info@my-machines.com")
        for value in ("€10.00", "1 part", "Standard", "8 min 13 s", "20.125 × 30 × 4 mm"):
            self.assertIn(value, html)
        self.assertNotIn("Prepared for", html)
        self.assertNotIn("<img", html)
        manufacturing = request(self.first.external_reference, "manufacturing_quote")
        name = "Synthetic & " + "Long customer name " * 5 + "<test>"
        manufacturing["contact"] = {"full_name": name, "email": "Synthetic@example.test"}
        manufacturing["estimate"].update(quantity=4, price=127.315, currency="KWD", print_time_seconds=3600.25)
        _, html = email_templates.render_email(manufacturing, "internal", "reply?test@example.test")
        for value in ("KWD 127.315", "4 parts", "1 h 0.25 s", "Synthetic &amp; ", "&lt;test&gt;",
                      "mailto:reply%3Ftest@example.test", manufacturing["estimate_reference"],
                      manufacturing["request_reference"]):
            self.assertIn(value, html)
        for label in ("Phone", "Company", "Additional requirements", "CRM record"):
            self.assertNotIn(label, html)
