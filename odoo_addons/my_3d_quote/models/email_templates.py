"""Versioned English transactional mail presentation."""

from decimal import Decimal
from html import escape
from pathlib import Path
from string import Template
from urllib.parse import quote


TEMPLATE_VERSION = 2
TEMPLATE = Template((Path(__file__).parent.parent / "templates/transactional_email.html").read_text(encoding="utf-8"))

COPY = {
    "estimate": (
        "Your 3D Printing Estimate",
        "Here is the estimate for your 3D print.",
        "This estimate is indicative and is not a binding offer to manufacture the part. "
        "Printing time describes machine time. Delivery dates are confirmed separately.",
    ),
    "confirmation": (
        "Manufacturing Quote Request Received",
        "The MyMachines team will review your technical requirements before preparing a formal manufacturing quotation.",
        "The estimated price is indicative. Reply to this email if you need to add or correct any details.",
    ),
    "notification": (
        "New Manufacturing Quote Request",
        "A new manufacturing request is ready for commercial review.",
        "Review the specifications and requirements before contacting the requester with a formal quotation.",
    ),
}

SECTION_HEADING = 'margin:20px 0 8px;color:#183c55;font-size:16px;line-height:1.3'
VALUE_STYLE = 'margin:0;overflow-wrap:anywhere;word-break:break-word'


def display_number(value, minimum_decimals=0):
    number = Decimal(str(value))
    if number and number.adjusted() < -6:
        return format(number.normalize(), "E")
    whole, _, decimals = format(number, ",f").partition(".")
    decimals = decimals.rstrip("0").ljust(minimum_decimals, "0")
    return f"{whole}.{decimals}" if decimals else whole


def display_duration(seconds):
    hours, seconds = divmod(Decimal(str(seconds)), 3600)
    minutes, seconds = divmod(seconds, 60)
    return " ".join(
        f"{display_number(number)} {unit}" for number, unit in ((hours, "h"), (minutes, "min"), (seconds, "s"))
        if number
    ) or "0 s"


def display_price(estimate):
    currency = estimate["currency"]
    amount = display_number(estimate["price"], minimum_decimals=2)
    return f"€{amount}" if currency == "EUR" else f"{currency} {amount}"


def highlight(label, value, note=""):
    note_html = f'<p style="margin:6px 0 0;font-size:14px">{escape(note)}</p>' if note else ""
    return (
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" bgcolor="#eff9ff"'
        ' style="width:100%;table-layout:fixed;background-color:#eff9ff">'
        '<tr><td style="padding:14px 16px;border-left:4px solid #39aaf5;color:#183c55">'
        f'<p style="margin:0 0 4px;font-size:13px;font-weight:bold">{escape(label)}</p>'
        f'<p style="{VALUE_STYLE};font-size:25px;line-height:1.2;font-weight:bold">{escape(value)}</p>'
        f'{note_html}</td></tr></table>'
    )


def specifications(estimate, quantity):
    dimensions = " × ".join(display_number(estimate["dimensions_mm"][axis]) for axis in "xyz")
    quality = estimate["quality"].replace("_", " ").replace("-", " ")
    fields = (
        ("Material", estimate["material"]),
        ("Print quality", quality[:1].upper() + quality[1:]),
        ("Quantity", quantity),
        ("Estimated printing time", display_duration(estimate["print_time_seconds"])),
        ("Model dimensions (X × Y × Z)", f"{dimensions} mm"),
    )
    # Inline blocks pair on wide clients and stack when space or styling is limited.
    cells = "".join(
        '<div style="display:inline-block;width:100%;max-width:244px;vertical-align:top">'
        '<div style="padding:8px 10px;font-size:14px;line-height:1.45">'
        f'<p style="margin:0 0 2px;color:#183c55;font-weight:bold">{escape(label)}</p>'
        f'<p style="{VALUE_STYLE}">{escape(value)}</p></div></div>'
        for label, value in fields
    )
    return (
        f'<h2 style="{SECTION_HEADING}">Technical specifications</h2>'
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" bgcolor="#f7f8fa"'
        ' style="width:100%;table-layout:fixed;background-color:#f7f8fa">'
        f'<tr><td style="padding:4px;font-size:0">{cells}</td></tr></table>'
    )


def details(title, fields):
    rows = []
    for label, value in fields:
        if value:
            text = escape(value).replace("\n", "<br>")
            rows.append(
                '<p style="margin:8px 0 0;overflow-wrap:anywhere;word-break:break-word">'
                f'<strong style="color:#183c55">{escape(label)}</strong><br>{text}</p>'
            )
    return f'<h2 style="{SECTION_HEADING}">{escape(title)}</h2>{"".join(rows)}' if rows else ""


def render_email(data, role, reply_to, crm_id=None):
    kind = "notification" if role == "internal" else "estimate" if data["kind"] == "email_estimate" else "confirmation"
    heading, intro, next_step = COPY[kind]
    person, estimate = data["contact"], data["estimate"]
    count = estimate["quantity"]
    quantity = f"{count:,} {'part' if count == 1 else 'parts'}"
    specs = specifications(estimate, quantity)
    price = display_price(estimate)
    references = [("Estimate reference", data["estimate_reference"])]
    if kind != "estimate":
        references.insert(0, ("Request reference", data["request_reference"]))

    if kind == "notification":
        content = [
            highlight("Next action", "Review required"),
            details("Customer details", [
                ("Name", person.get("full_name")), ("Email", person["email"]),
                ("Company", person.get("company")), ("Phone", person.get("phone")),
            ]),
            specs,
            details("Price indication", [("Estimated price", price)]),
            details("Additional requirements", [("Requester notes", person.get("additional_requirements"))]),
            details("References", references),
            details("CRM", [("CRM record", f"#{crm_id}" if crm_id else "")]),
        ]
    else:
        references.append(("Prepared for", person.get("full_name")))
        summary = (highlight("Estimated price", price, f"Quantity: {quantity}") if kind == "estimate"
                   else highlight("Status", "Request received", f"Indicative estimated price: {price}"))
        content = [summary, specs, details("References", references)]

    reply_contact = ""
    if reply_to.casefold() != "info@my-machines.com":
        contact = escape(reply_to)
        address = quote(reply_to, safe="@")
        reply_contact = (
            '<p style="margin:6px 0 0;overflow-wrap:anywhere">Reply address: '
            f'<a href="mailto:{address}" style="color:#183c55;text-decoration:underline">{contact}</a></p>'
        )
    return heading, TEMPLATE.substitute(heading=escape(heading), intro=escape(intro), content="".join(content),
                                        next_step=escape(next_step), reply_contact=reply_contact)
