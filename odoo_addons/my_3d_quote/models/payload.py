"""Allowlisted v1 wire data shared by delivery and receipt reconciliation."""

import math
import re
import unicodedata


KINDS = ("email_estimate", "manufacturing_quote")
REFERENCE = re.compile(r"[0-9a-f]{32}")
SHA256 = re.compile(r"[0-9a-f]{64}")
LOCAL_PART = re.compile(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]{1,64}")
DOMAIN_LABEL = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?")
ATTRIBUTION_FIELDS = ("utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content")


class InvalidPayload(ValueError):
    """Invalid or unsupported wire data. Never include a submitted value."""


def _object(value, required, optional=()):
    if type(value) is not dict or len(value) > len(required) + len(optional):
        raise InvalidPayload
    keys = value.keys()
    if not keys >= set(required) or keys - set(required) - set(optional):
        raise InvalidPayload
    return value


def reference(value, pattern=REFERENCE):
    if type(value) is not str or len(value) > 64 or not pattern.fullmatch(value):
        raise InvalidPayload
    return value


def _text(value, maximum, *, required=False, multiline=False):
    if type(value) is not str or len(value) > maximum:
        raise InvalidPayload
    if any(unicodedata.category(char) in ("Cc", "Cs") and not (multiline and char in "\n\t") for char in value):
        raise InvalidPayload
    value = value.strip()
    if required and not value:
        raise InvalidPayload
    return value


def _mailbox(value):
    email = _text(value, 254, required=True)
    local, separator, domain = email.partition("@")
    if (not separator or not LOCAL_PART.fullmatch(local) or local.startswith(".")
            or local.endswith(".") or ".." in local or "." not in domain
            or not all(DOMAIN_LABEL.fullmatch(label) for label in domain.split("."))):
        raise InvalidPayload
    return f"{local}@{domain.lower()}"


def _integer(value, minimum=1, maximum=2**31 - 1):
    if type(value) is not int or not minimum <= value <= maximum:
        raise InvalidPayload
    return value


def _number(value, minimum=0, maximum=1e15, *, positive=False):
    if (type(value) not in (int, float) or not minimum <= value <= maximum
            or not math.isfinite(value) or (positive and value == 0)):
        raise InvalidPayload
    return float(value) if value else 0.0


def _axes(value, *, rotation=False):
    value = _object(value, ("x", "y", "z"))
    return {axis: _number(value[axis], -1e15 if rotation else 0) for axis in ("x", "y", "z")}


def _contact(value, kind):
    required = ("email", "privacy_acknowledged", "privacy_notice_version", "privacy_recorded_at", "marketing_consent")
    optional = ("full_name", "attribution")
    if kind == "manufacturing_quote":
        optional += ("company", "phone", "additional_requirements")
    value = _object(value, required, optional)
    if value["privacy_acknowledged"] is not True or type(value["marketing_consent"]) is not bool:
        raise InvalidPayload
    result = {
        "email": _mailbox(value["email"]),
        "full_name": _text(value.get("full_name", ""), 120, required=kind == "manufacturing_quote"),
        "privacy_acknowledged": True,
        "privacy_notice_version": _text(value["privacy_notice_version"], 80, required=True),
        "privacy_recorded_at": _integer(value["privacy_recorded_at"], maximum=253402300799),
        "marketing_consent": value["marketing_consent"],
    }
    for key, maximum in (("company", 160), ("phone", 40), ("additional_requirements", 2000)):
        if key in optional:
            result[key] = _text(value.get(key, ""), maximum, multiline=key == "additional_requirements")
    attribution = _object(value.get("attribution", {}), (), ATTRIBUTION_FIELDS)
    result["attribution"] = {
        key: cleaned for key, text in attribution.items() if (cleaned := _text(text, 128))
    }
    return result


def _provenance(value):
    value = _object(value, ("application", "slicer", "technical_configuration_sha256", "profiles_sha256"))
    app = _object(value["application"], ("version", "source_sha256"))
    profiles = _object(value["profiles_sha256"], ("printer", "process", "filament"))
    slicer = _object(value["slicer"], ("name",), ("build", "runtime_filament_sha256"))
    result = {
        "application": {"version": _text(app["version"], 80, required=True),
                        "source_sha256": reference(app["source_sha256"], SHA256)},
        "technical_configuration_sha256": reference(value["technical_configuration_sha256"], SHA256),
        "profiles_sha256": {key: reference(digest, SHA256) for key, digest in profiles.items()},
        "slicer": {"name": _text(slicer["name"], 80, required=True)},
    }
    if "build" in slicer:
        build = _object(slicer["build"], ("version", "architecture"))
        result["slicer"]["build"] = {key: _text(part, 80, required=True) for key, part in build.items()}
    if "runtime_filament_sha256" in slicer:
        result["slicer"]["runtime_filament_sha256"] = reference(slicer["runtime_filament_sha256"], SHA256)
    return result


def _estimate(value):
    required = (
        "material", "quality", "machine_id", "quantity", "dimensions_mm", "rotation_degrees",
        "print_time_seconds", "filament_g", "price", "currency", "configuration_revision",
        "provenance", "original_stl",
    )
    value = _object(value, required, ("filament_mm", "filament_cm3"))
    original = _object(value["original_stl"], ("sha256", "size_bytes"))
    currency = _text(value["currency"], 3, required=True)
    if not re.fullmatch(r"[A-Z]{3}", currency):
        raise InvalidPayload
    result = {
        "quantity": _integer(value["quantity"]),
        "dimensions_mm": _axes(value["dimensions_mm"]),
        "rotation_degrees": _axes(value["rotation_degrees"], rotation=True),
        "print_time_seconds": _number(value["print_time_seconds"], positive=True),
        "filament_g": _number(value["filament_g"], positive=True),
        "price": _number(value["price"]),
        "currency": currency,
        "configuration_revision": reference(value["configuration_revision"]),
        "provenance": _provenance(value["provenance"]),
        "original_stl": {"sha256": reference(original["sha256"], SHA256),
                         "size_bytes": _integer(original["size_bytes"])},
    }
    for key in ("material", "quality", "machine_id"):
        result[key] = _text(value[key], 120, required=True)
    for key in ("filament_mm", "filament_cm3"):
        if key in value:
            result[key] = _number(value[key])
    return result


def normalize(value):
    value = _object(
        value, ("schema_version", "installation_reference", "estimate_reference", "request_reference",
                "kind", "contact", "estimate"), ("original_filename", "manufacturing_file_reference"),
    )
    if _integer(value["schema_version"]) != 1 or value["kind"] not in KINDS:
        raise InvalidPayload
    kind = value["kind"]
    result = {
        "schema_version": 1,
        "installation_reference": reference(value["installation_reference"]),
        "estimate_reference": reference(value["estimate_reference"]),
        "request_reference": reference(value["request_reference"]),
        "kind": kind,
        "contact": _contact(value["contact"], kind),
        "estimate": _estimate(value["estimate"]),
    }
    if "original_filename" in value:
        filename = _text(value["original_filename"], 255, required=True)
        if (kind != "manufacturing_quote" or not filename.lower().endswith(".stl")
                or any(char in filename for char in "/\\:")):
            raise InvalidPayload
        result["original_filename"] = filename
    if "manufacturing_file_reference" in value:
        file_ref = reference(value["manufacturing_file_reference"])
        if kind != "manufacturing_quote" or file_ref != result["request_reference"]:
            raise InvalidPayload
        result["manufacturing_file_reference"] = file_ref
    return result
