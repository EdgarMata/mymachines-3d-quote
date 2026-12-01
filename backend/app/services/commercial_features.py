"""Startup-only commercial switches and bounded private snapshot storage settings."""

import os
from dataclasses import dataclass
from pathlib import Path

from app.api_config import boolean_setting
from app.services.printing_config import PROJECT_ROOT


@dataclass(frozen=True)
class CommercialFeatures:
    lead_capture: bool = False
    odoo: bool = False
    email: bool = False
    analytics: bool = False
    campaign_attribution: bool = False
    requests: bool = False
    storage_dir: Path | None = None
    retention_seconds: int = 86400
    max_snapshots: int = 10000
    max_database_bytes: int = 64 * 1024 * 1024
    cleanup_batch_size: int = 100
    cleanup_interval_seconds: int = 300
    request_retention_seconds: int = 7776000
    manufacturing_retention_seconds: int = 7776000
    max_requests: int = 10000
    max_manufacturing_bytes: int = 32 * 1024 * 1024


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
    if limits["max_database_bytes"] < 131072:
        raise ValueError("COMMERCIAL_MAX_DATABASE_BYTES must be at least 131072 for the versioned schema.")
    path = os.getenv("COMMERCIAL_STORAGE_DIR")
    directory = Path(path) if path else None
    if path is not None:
        forbidden = (PROJECT_ROOT.resolve(), Path(__file__).resolve().parents[2],
                     Path("/usr/share/nginx/html"))
        if (not path or not directory.is_absolute() or ".." in directory.parts
                or directory == Path("/")
                or any(directory.resolve().is_relative_to(root) for root in forbidden)):
            raise ValueError("COMMERCIAL_STORAGE_DIR must be a private absolute directory outside application roots.")
    if switches["lead_capture"] and directory is None:
        raise ValueError("Lead capture requires COMMERCIAL_STORAGE_DIR.")
    if switches["requests"] and not switches["lead_capture"]:
        raise ValueError("Commercial requests require lead capture.")
    if limits["manufacturing_retention_seconds"] > limits["request_retention_seconds"]:
        raise ValueError("Manufacturing retention must not exceed request retention.")
    if limits["request_retention_seconds"] < limits["retention_seconds"]:
        raise ValueError("Request retention must cover the estimate authorization lifetime.")
    return CommercialFeatures(**switches, storage_dir=directory, **limits)
