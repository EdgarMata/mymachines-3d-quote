"""Versioned English transactional mail presentation."""

from html import escape
from pathlib import Path
from string import Template


TEMPLATE_VERSION = 1
TEMPLATE = Template((Path(__file__).parent.parent / "templates/transactional_email.html").read_text(encoding="utf-8"))

COPY = {
    "estimate": (
        "Your 3D Printing Estimate",
        "Thank you for requesting a 3D printing estimate.",
        "This estimate is indicative and is not a binding offer to manufacture the part.",
    ),
    "confirmation": (
        "Manufacturing Quote Request Received",
        "We have received your manufacturing quote request.",
        "Our team will review it. The estimate is indicative, and production has not been approved or scheduled.",
    ),
    "notification": (
        "New Manufacturing Quote Request",
        "A new manufacturing quote request is ready for commercial review.",
        "Review the technical details and contact the requester before issuing a formal quotation.",
    ),
}


def render_email(data, role, reply_to, crm_id=None):
    kind = "notification" if role == "internal" else "estimate" if data["kind"] == "email_estimate" else "confirmation"
    heading, intro, next_step = COPY[kind]
    person, estimate = data["contact"], data["estimate"]
    dimensions = " × ".join(f"{estimate['dimensions_mm'][axis]:.2f}" for axis in "xyz")
    hours, seconds = divmod(round(estimate["print_time_seconds"]), 3600)
    minutes, seconds = divmod(seconds, 60)
    fields = [
        ("Estimate reference", data["estimate_reference"]),
        ("Customer", person["full_name"]),
        ("Material", estimate["material"]),
        ("Print quality", estimate["quality"]),
        ("Quantity", str(estimate["quantity"])),
        ("Model dimensions", f"{dimensions} mm"),
        ("Estimated manufacturing time", f"{hours} h {minutes:02} min {seconds:02} s"),
        ("Estimated price", f"{estimate['price']:.2f} {estimate['currency']}"),
    ]
    if kind != "estimate":
        fields.insert(0, ("Request reference", data["request_reference"]))
    if kind == "notification":
        fields += [
            ("Email", person["email"]), ("Company", person["company"]), ("Phone", person["phone"]),
            ("Additional requirements", person["additional_requirements"]),
            ("CRM record", f"#{crm_id}" if crm_id else ""),
        ]
    details = "".join(f'<dt style="font-weight:bold">{escape(label)}</dt><dd style="margin:0 0 8px;'
                      f'white-space:pre-wrap">{escape(value)}</dd>' for label, value in fields if value)
    return heading, TEMPLATE.substitute(heading=escape(heading), intro=escape(intro), details=details,
                                        next_step=escape(next_step), contact=escape(reply_to))
