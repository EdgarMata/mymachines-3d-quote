"""Run native cron mail delivery against an isolated loopback SMTP sink."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from email import policy
from email.parser import BytesParser
from io import StringIO
import logging
from socketserver import StreamRequestHandler, ThreadingTCPServer
import threading

from odoo import SUPERUSER_ID, api
from odoo.addons.base.models.ir_mail_server import MailDeliveryException
from odoo.addons.my_3d_quote.models.mail_privacy import MailDiagnostic, quote_mail_log_scope
from odoo.addons.my_3d_quote.tests.fixtures import destination, request


QUOTE_RECIPIENT = "quote-rejection@example.test"
ORDINARY_RECIPIENT = "ordinary-rejection@example.test"
AMBIGUOUS_RECIPIENT = "drop-after-data@example.test"
ACCEPTED_RECIPIENT = "accepted@example.test"
RAW_REPLY = "synthetic-relay-reply"
ORDINARY_REPLY = "synthetic-ordinary-reply"
CONNECT_REPLY = "synthetic-connect-failure"
BODY_MARKER = "synthetic-body-marker"
AUTH_MARKER = "synthetic-auth-marker"
NATIVE_LOGGER = "odoo.addons.base.models.ir_mail_server"


class Receiver(ThreadingTCPServer):
    daemon_threads = True

    def __init__(self):
        super().__init__(("127.0.0.1", 0), SMTP)
        self.messages = []
        self.banner_rejected = False
        self.rejection_barrier = None
        self.rejections = []
        self.disconnects = 0


class SMTP(StreamRequestHandler):
    def reply(self, text):
        self.wfile.write(text + b"\r\n")

    def handle(self):
        if self.server.banner_rejected:
            self.reply(f"421 {CONNECT_REPLY} {AUTH_MARKER}".encode())
            return
        self.reply(b"220 loopback sink")
        drop = False
        while line := self.rfile.readline():
            command = line.split(b" ", 1)[0].strip().upper()
            if command == b"RCPT" and b"-rejection@" in line:
                if self.server.rejection_barrier is not None:
                    self.server.rejection_barrier.wait()
                self.server.rejections.append(line)
                marker = ORDINARY_REPLY if ORDINARY_RECIPIENT.encode() in line else f"{RAW_REPLY} {AUTH_MARKER}"
                self.reply(b"550 " + marker.encode() + b" " + line.strip())
            elif command == b"RCPT":
                drop = AMBIGUOUS_RECIPIENT.encode() in line
                self.reply(b"250 ok")
            elif command == b"DATA":
                self.reply(b"354 end with a dot")
                body = []
                while data := self.rfile.readline():
                    if data == b".\r\n":
                        break
                    body.append(data[1:] if data.startswith(b"..") else data)
                if drop:
                    self.server.disconnects += 1
                    return
                self.server.messages.append(BytesParser(policy=policy.default).parsebytes(b"".join(body)))
                self.reply(b"250 accepted")
            elif command == b"QUIT":
                self.reply(b"221 bye")
                return
            else:
                self.reply(b"250 ok")


@contextmanager
def capture_diagnostics():
    output = StringIO()
    handler = logging.StreamHandler(output)
    handler.setFormatter(logging.Formatter("%(levelname)s %(name)s %(message)s"))
    loggers = [logging.getLogger(name) for name in (
        NATIVE_LOGGER, "odoo.addons.mail.models.mail_mail",
        "odoo.addons.my_3d_quote.models.mail_privacy", "odoo.sql_db",
    )]
    settings = [(logger.level, logger.propagate) for logger in loggers]
    for logger in loggers:
        logger.setLevel(logging.INFO)
        logger.propagate = False
        logger.addHandler(handler)
    try:
        yield output
    finally:
        for logger, (level, propagate) in zip(loggers, settings, strict=True):
            logger.removeHandler(handler)
            logger.setLevel(level)
            logger.propagate = propagate


def assert_private(output):
    for marker in (ACCEPTED_RECIPIENT, QUOTE_RECIPIENT, AMBIGUOUS_RECIPIENT, RAW_REPLY, CONNECT_REPLY,
                   BODY_MARKER, AUTH_MARKER):
        assert marker not in output, f"Protected log contains the synthetic marker {marker!r}"


def assert_ordinary_failure(output, mail_id):
    assert ORDINARY_RECIPIENT in output and ORDINARY_REPLY in output
    assert f"quote_mail mail_id={mail_id} " not in output


def run(root_env):
    assert root_env.cr.dbname == "quote_test"
    with Receiver() as sink:
        thread = threading.Thread(target=sink.serve_forever, daemon=True)
        thread.start()
        try:
            perform_queue_checks(root_env, sink)
        finally:
            sink.shutdown()
            thread.join()


def perform_queue_checks(root_env, sink):
    profile = root_env["ir.mail_server"].create({
        "name": "Synthetic Privacy Sink", "smtp_host": "127.0.0.1", "smtp_port": sink.server_address[1],
        "from_filter": "example.test",
    })
    mapped = destination(root_env, "MailPrivacy")
    mapped.write({
        "email_enabled": True, "email_server_id": profile.id, "email_sender": "quotes@example.test",
        "email_reply_to": "reply@example.test", "email_internal_recipient": "team@example.test",
        "email_customer_allowlist": f"{ACCEPTED_RECIPIENT}\n{QUOTE_RECIPIENT}\n{AMBIGUOUS_RECIPIENT}",
    })
    service = root_env["my_3d_quote.installation"].with_user(mapped.integration_user_id)

    def queue(address):
        payload = request(mapped.external_reference)
        payload["contact"].update(email=address, full_name=BODY_MARKER)
        assert service.queue_quote_email("customer", mapped.email_policy_reference, payload)["mail_state"] == "outgoing"
        mail = mapped._email_receipt("customer", payload["request_reference"]).mail_id
        return payload, mail.id

    def ordinary_mail():
        return root_env["mail.mail"].create({
            "subject": "Your 3D Printing Estimate", "email_from": mapped.email_sender,
            "email_to": ORDINARY_RECIPIENT, "body_html": "<p>Ordinary synthetic mail</p>",
            "mail_server_id": profile.id, "auto_delete": False,
        }).id

    _, success = queue(ACCEPTED_RECIPIENT)
    rejected_payload, rejected = queue(QUOTE_RECIPIENT)
    ordinary = ordinary_mail()
    _, raising = queue(QUOTE_RECIPIENT)
    _, connection_failure = queue(QUOTE_RECIPIENT)
    _, ambiguous = queue(AMBIGUOUS_RECIPIENT)
    _, concurrent_quote = queue(QUOTE_RECIPIENT)
    concurrent_ordinary = ordinary_mail()
    root_env.cr.commit()

    # A fresh cursor with no quote context is the native asynchronous queue path.
    with root_env.registry.cursor() as cr, capture_diagnostics() as log:
        cron = api.Environment(cr, SUPERUSER_ID, {})
        model = cron["mail.mail"]
        model.process_email_queue(ids=[success, rejected, ordinary])
        assert model.browse(success).state == "sent"
        assert model.browse(rejected).state == model.browse(ordinary).state == "exception"
        text = log.getvalue()
        assert f"quote_mail mail_id={success} state=sent" in text
        expected = f"quote_mail mail_id={rejected} state=exception category=smtp_recipient_rejected smtp_code=550"
        assert expected in text
        assert_ordinary_failure(text, ordinary)
        assert_private(text)
        assert len(sink.messages) == 1
        received = sink.messages[0]
        assert received["Subject"] == "Your 3D Printing Estimate"
        assert all(received.get_body(preferencelist=(kind,)) for kind in ("html", "plain"))
        assert len(sink.rejections) == 2

        log.seek(0)
        log.truncate()
        try:
            model.browse(raising).send(raise_exception=True)
        except MailDeliveryException as error:
            assert str(error) == "Quote mail delivery failed."
            assert error.__cause__ is None and error.__context__ is None
        else:
            raise AssertionError("Expected the native send to fail")
        assert model.browse(raising).state == "exception"
        assert f"quote_mail mail_id={raising} state=interrupted category=smtp_recipient_rejected smtp_code=550" in log.getvalue()
        assert_private(log.getvalue())
        assert "Traceback" not in log.getvalue()

        log.seek(0)
        log.truncate()
        sink.banner_rejected = True
        model.process_email_queue(ids=[connection_failure])
        assert model.browse(connection_failure).state == "exception"
        assert f"quote_mail mail_id={connection_failure} state=exception category=smtp_error smtp_code=421" in log.getvalue()
        assert_private(log.getvalue())
        assert len(sink.rejections) == 3 and len(sink.messages) == 1

        log.seek(0)
        log.truncate()
        sink.banner_rejected = False
        model.process_email_queue(ids=[ambiguous])
        assert model.browse(ambiguous).state == "exception"
        assert f"quote_mail mail_id={ambiguous} state=interrupted category=smtp_disconnected" in log.getvalue()
        assert "Quote mail delivery failed." in log.getvalue()
        assert_private(log.getvalue())
        model.process_email_queue(ids=[ambiguous])
        assert sink.disconnects == 1

    # The receipt remains terminal for enqueue even though Odoo SMTP failed.
    root_env.invalidate_all()
    lookup = service.get_quote_email_status(mapped.external_reference, "customer", rejected_payload["request_reference"])
    assert lookup["mail_state"] == "exception"
    assert service.queue_quote_email("customer", mapped.email_policy_reference, rejected_payload) == lookup
    assert mapped._email_receipt("customer", rejected_payload["request_reference"]).mail_id.id == rejected
    assert len(sink.rejections) == 3
    assert_concurrent_delivery(root_env.registry, sink, concurrent_quote, concurrent_ordinary)
    assert_nested_logging()


def assert_concurrent_delivery(registry, sink, quote_id, ordinary_id):
    def deliver(mail_id, context):
        with registry.cursor() as cr:
            model = api.Environment(cr, SUPERUSER_ID, context)["mail.mail"]
            model.process_email_queue(ids=[mail_id])
            assert model.browse(mail_id).state == "exception"

    # Both real SMTP sessions reach RCPT before either receives its rejection.
    # The ordinary caller supplies spoofed context flags when sending.
    sink.rejection_barrier = threading.Barrier(2, timeout=15)
    with capture_diagnostics() as log, ThreadPoolExecutor(max_workers=2) as pool:
        quote = pool.submit(deliver, quote_id, {})
        ordinary = pool.submit(deliver, ordinary_id, {"quote_mail": True, "my_3d_quote_mail_send": True})
        quote.result()
        ordinary.result()
    output = log.getvalue()
    assert f"quote_mail mail_id={quote_id} state=exception category=smtp_recipient_rejected smtp_code=550" in output
    assert_ordinary_failure(output, ordinary_id)
    assert_private(output)
    assert len(sink.rejections) == 5


def assert_nested_logging():
    native = logging.getLogger(NATIVE_LOGGER)
    with capture_diagnostics() as log, quote_mail_log_scope(MailDiagnostic()):
        native.warning("synthetic-nested-private")
        with quote_mail_log_scope(None):
            native.warning("synthetic-nested-ordinary")
        native.warning("synthetic-nested-private-after-ordinary")
    assert "synthetic-nested-private" not in log.getvalue()
    assert "synthetic-nested-ordinary" in log.getvalue()


run(env)
print("Native SMTP privacy passed: mixed and concurrent queues, MIME, safe 550/421 and disconnect diagnostics, and receipt replay.")
