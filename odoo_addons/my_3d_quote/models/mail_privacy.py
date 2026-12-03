"""Protect quote mail diagnostics during the native Odoo send operation."""

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from itertools import groupby
import logging
import smtplib
import sys

import psycopg2

from odoo import api, models
from odoo.addons.base.models.ir_mail_server import MailDeliveryException
from odoo.exceptions import AccessError, MissingError


_logger = logging.getLogger(__name__)
_send_scope = ContextVar("my_3d_quote_mail_send", default=None)
_SMTP_LOGGER = "odoo.addons.base.models.ir_mail_server"
_LOGGERS = ("odoo.addons.mail.models.mail_mail", _SMTP_LOGGER, "odoo.sql_db")
_FAILURES = (
    (smtplib.SMTPRecipientsRefused, "smtp_recipient_rejected"),
    (smtplib.SMTPAuthenticationError, "smtp_authentication"),
    (smtplib.SMTPSenderRefused, "smtp_sender_rejected"),
    (smtplib.SMTPDataError, "smtp_data_rejected"),
    (smtplib.SMTPServerDisconnected, "smtp_disconnected"),
    (smtplib.SMTPException, "smtp_error"),
)


@dataclass
class MailDiagnostic:
    category: str = "mail_error"
    smtp_code: int | None = None

    def capture(self, error):
        # Follow the typed SMTP cause. Never parse a translated exception or relay response.
        for _ in range(8):
            if error is None:
                return
            for error_type, category in _FAILURES:
                if isinstance(error, error_type):
                    self.category = category
                    if isinstance(error, smtplib.SMTPRecipientsRefused):
                        values = (reply[0] for reply in error.recipients.values() if isinstance(reply, tuple) and reply)
                    else:
                        values = (getattr(error, "smtp_code", None),)
                    codes = {code for code in values if type(code) is int and 400 <= code <= 599}
                    self.smtp_code = next(iter(codes)) if len(codes) == 1 else None
                    return
            error = error.__cause__ or error.__context__


class QuoteMailLogFilter(logging.Filter):
    def filter(self, record):
        diagnostic = _send_scope.get()
        if diagnostic is None:
            return True
        if record.exc_info:
            diagnostic.capture(record.exc_info[1])
        elif record.name == _SMTP_LOGGER:
            # Native send_email logs the formatted SMTP exception without exc_info.
            diagnostic.capture(sys.exc_info()[1])
        # These native records can include the envelope and the full SMTP reply
        # even at INFO level or in SQL that stores the queue failure reason.
        # The send wrapper emits a safe outcome instead.
        return False


_log_filter = QuoteMailLogFilter()


def install_mail_log_filter():
    for name in _LOGGERS:
        logging.getLogger(name).addFilter(_log_filter)


@contextmanager
def quote_mail_log_scope(diagnostic):
    token = _send_scope.set(diagnostic)
    try:
        yield
    finally:
        _send_scope.reset(token)


class QuoteMailPrivacy(models.Model):
    _inherit = "mail.mail"

    def send(self, *args, **kwargs):
        # The private receipt is the authority for ownership, across cron and
        # fresh cursors. The elevation only reads the association for these IDs.
        receipts = self.env["my_3d_quote.email.receipt"].sudo().search_fetch([
            ("mail_id", "in", self.ids),
        ], ["mail_id"])
        owned = set(receipts.mail_id.ids)
        if not owned:
            with quote_mail_log_scope(None):
                return super().send(*args, **kwargs)
        result = None
        for is_owned, mails in groupby(self, key=lambda mail: mail.id in owned):
            if is_owned:
                for mail in mails:
                    result = mail._send_quote_mail(*args, **kwargs)
            else:
                ordinary = self.browse([mail.id for mail in mails])
                with quote_mail_log_scope(None):
                    result = super(QuoteMailPrivacy, ordinary).send(*args, **kwargs)
        return result

    def _send_quote_mail(self, *args, **kwargs):
        self.ensure_one()
        diagnostic = MailDiagnostic()
        error_type = None
        state = "interrupted"
        with quote_mail_log_scope(diagnostic):
            try:
                result = super().send(*args, **kwargs)
                mail_state = self.exists().state
                state = mail_state if mail_state in ("outgoing", "sent", "exception", "cancel") else "unknown"
            except (psycopg2.Error, AccessError, MissingError) as exc:
                # Preserve database retry and ORM errors without displaying
                # an implicit SMTP exception from native failure handling.
                raise exc from None
            except Exception as exc:
                diagnostic.capture(exc)
                if isinstance(exc, MemoryError):
                    error_type = MemoryError
                elif isinstance(exc, smtplib.SMTPServerDisconnected):
                    error_type = smtplib.SMTPServerDisconnected
                else:
                    error_type = MailDeliveryException
        if state == "sent":
            _logger.info("quote_mail mail_id=%s state=sent", self.id)
        elif state in ("exception", "interrupted"):
            _logger.warning("quote_mail mail_id=%s state=%s category=%s smtp_code=%s",
                            self.id, state, diagnostic.category, diagnostic.smtp_code or "unavailable")
        if error_type:
            # The queue can log an escaping exception after the scope is reset.
            # Raise without the original message or chained SMTP traceback.
            raise error_type("Quote mail delivery failed.") from None
        return result


class QuoteMailServerPrivacy(models.Model):
    _inherit = "ir.mail_server"

    @api.model
    def connect(self, *args, **kwargs):
        try:
            return super().connect(*args, **kwargs)
        except Exception as exc:
            # Native send can handle a connection rejection without logging
            # the exception. Retain its typed numeric code while it is available.
            diagnostic = _send_scope.get()
            if diagnostic is not None:
                diagnostic.capture(exc)
            raise
