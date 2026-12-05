"""Startup-only commercial switches and bounded private snapshot storage settings."""

import os
from dataclasses import dataclass
from pathlib import Path

from app.api_config import boolean_setting
from app.services.printing_config import PROJECT_ROOT
from app.services.campaign_attribution import campaign_catalog

MIN_ANALYTICS_RETENTION = 60
MAX_ANALYTICS_RETENTION = 90 * 86400
MIN_ANALYTICS_DATABASE_BYTES = 128 * 1024
MAX_ANALYTICS_DATABASE_BYTES = 64 * 1024 * 1024
MIN_COMMERCIAL_DATABASE_BYTES = 128 * 1024
MAX_COMMERCIAL_SETTING = 999_999_999_999


@dataclass(frozen=True)
class CommercialFeatures:
    lead_capture: bool = False
    odoo: bool = False
    email: bool = False
    analytics: bool = False
    campaign_attribution: bool = False
    requests: bool = False
    storage_dir: Path | None = None
    analytics_storage_dir: Path | None = None
    analytics_retention_seconds: int = 30 * 86400
    analytics_max_database_bytes: int = 8 * 1024 * 1024
    campaign_catalog: frozenset[str] = frozenset()
    retention_seconds: int = 86400
    max_snapshots: int = 10000
    max_database_bytes: int = 512 * 1024 * 1024
    cleanup_batch_size: int = 100
    cleanup_interval_seconds: int = 300
    request_retention_seconds: int = 7776000
    manufacturing_retention_seconds: int = 7776000
    max_requests: int = 10000
    max_manufacturing_bytes: int = 256 * 1024 * 1024


def load_commercial_features() -> CommercialFeatures:
    switches = {
        key: boolean_setting(f"COMMERCIAL_{key.upper()}_ENABLED", False)
        for key in ("lead_capture", "odoo", "email", "analytics", "campaign_attribution", "requests")
    }
    limits = {}
    for key in ("retention_seconds", "max_snapshots", "max_database_bytes",
                "cleanup_batch_size", "cleanup_interval_seconds", "request_retention_seconds",
                "manufacturing_retention_seconds", "max_requests", "max_manufacturing_bytes"):
        raw = os.getenv(f"COMMERCIAL_{key.upper()}", str(getattr(CommercialFeatures(), key)))
        if not raw.isascii() or not raw.isdecimal() or len(raw) > 12 or int(raw) < 1:
            raise ValueError(f"COMMERCIAL_{key.upper()} must be a positive integer.")
        limits[key] = int(raw)
    # SQLite needs room for its schema and indexes before it can store a row.
    if limits["max_database_bytes"] < MIN_COMMERCIAL_DATABASE_BYTES:
        raise ValueError("COMMERCIAL_MAX_DATABASE_BYTES must be at least 131072 for the versioned schema.")
    directory = private_path("COMMERCIAL_STORAGE_DIR")
    if switches["lead_capture"] and directory is None:
        raise ValueError("Lead capture requires COMMERCIAL_STORAGE_DIR.")
    if switches["requests"] and not switches["lead_capture"]:
        raise ValueError("Commercial requests require lead capture.")
    if limits["manufacturing_retention_seconds"] > limits["request_retention_seconds"]:
        raise ValueError("Manufacturing retention must not exceed request retention.")
    if limits["request_retention_seconds"] < limits["retention_seconds"]:
        raise ValueError("Request retention must cover the estimate authorization lifetime.")
    measurement = {}
    if os.getenv("APP_ENV", "development") == "development":
        try:
            measurement["campaign_catalog"] = campaign_catalog(os.getenv("COMMERCIAL_CAMPAIGN_CATALOG", "[]"))
        except (ValueError, RecursionError):
            pass  # An invalid catalog disables only campaign matching.
    # Protected reporting can read retained evidence when collection is disabled.
    # Collection and attribution still enforce their development-only gates.
    try:
        analytics_dir = private_path("COMMERCIAL_ANALYTICS_STORAGE_DIR")
        if analytics_dir is not None:
            resolved = analytics_dir.resolve()
            for other in (directory, private_path("ADMIN_STORAGE_DIR"), private_path("CONFIGURATION_STORAGE_DIR")):
                if other and (resolved.is_relative_to(other.resolve()) or other.resolve().is_relative_to(resolved)):
                    raise ValueError("Analytics requires a separate private directory.")
        retention = analytics_limit("COMMERCIAL_ANALYTICS_RETENTION_SECONDS", 30 * 86400,
                                    MIN_ANALYTICS_RETENTION, MAX_ANALYTICS_RETENTION)
        capacity = analytics_limit("COMMERCIAL_ANALYTICS_MAX_DATABASE_BYTES", 8 * 1024 * 1024,
                                   MIN_ANALYTICS_DATABASE_BYTES, MAX_ANALYTICS_DATABASE_BYTES)
        measurement.update(analytics_storage_dir=analytics_dir, analytics_retention_seconds=retention,
                           analytics_max_database_bytes=capacity)
    except (ValueError, OSError, RuntimeError):
        pass  # No optional storage configuration can disable quoting.
    return CommercialFeatures(**switches, storage_dir=directory, **limits, **measurement)


def analytics_limit(name, default, minimum, maximum):
    value = os.getenv(name, str(default))
    if not value.isascii() or not value.isdecimal() or len(value) > 9 or not minimum <= int(value) <= maximum:
        raise ValueError("Invalid analytics limit.")
    return int(value)


def private_path(name):
    value = os.getenv(name)
    if value is None:
        return None
    path = Path(value)
    forbidden = (PROJECT_ROOT.resolve(), Path(__file__).resolve().parents[2], Path("/usr/share/nginx/html"))
    if (not path.is_absolute() or ".." in path.parts or path == Path("/")
            or any(path.resolve().is_relative_to(root) for root in forbidden)):
        raise ValueError(f"{name} must be a private absolute directory outside application roots.")
    return path
