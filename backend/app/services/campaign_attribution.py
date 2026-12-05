"""Allowlisted first-touch campaign metadata for the synthetic preview."""

import json
import os
import re


FIELDS = ("utm_source", "utm_medium", "utm_campaign", "utm_content", "utm_term")
VALUE = re.compile(r"[a-z0-9][a-z0-9_-]{0,47}")
MAX_HEADER_BYTES = 400
MAX_CAMPAIGN_COMBINATIONS = 32


def unique_fields(pairs):
    value = dict(pairs)
    if len(value) != len(pairs):
        raise ValueError("Duplicate campaign field.")
    return value


def campaign_key(value):
    if (type(value) is not dict or not value.get("utm_source") or not value.keys() <= set(FIELDS)
            or any(type(item) is not str or not VALUE.fullmatch(item) for item in value.values())):
        raise ValueError("Invalid campaign metadata.")
    return json.dumps(value, separators=(",", ":"), sort_keys=True)


def campaign_catalog(raw):
    if len(raw) > 16000:
        raise ValueError("Campaign catalog exceeds its budget.")
    entries = json.loads(raw, object_pairs_hook=unique_fields)
    if type(entries) is not list or len(entries) > MAX_CAMPAIGN_COMBINATIONS:
        raise ValueError("Invalid campaign catalog.")
    return frozenset(campaign_key(entry) for entry in entries)


def campaign_available(settings):
    return (os.getenv("APP_ENV", "development") == "development"
            and settings.campaign_attribution and bool(settings.campaign_catalog))


def approved_campaign(settings, value):
    if value is not None and campaign_available(settings):
        try:
            if campaign_key(value) in settings.campaign_catalog:
                return value
        except ValueError:
            pass
    return None


def campaign_from_headers(settings, headers):
    if not campaign_available(settings):
        return None
    values = headers.getlist("x-quote-campaign")
    if len(values) != 1 or len(values[0]) > MAX_HEADER_BYTES:
        return None
    try:
        return approved_campaign(settings, json.loads(values[0], object_pairs_hook=unique_fields))
    except (ValueError, RecursionError):
        return None
