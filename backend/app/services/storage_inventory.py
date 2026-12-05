"""Bounded aggregate measurements for the protected storage inventory."""

import os
import re
import sqlite3
from itertools import islice

from app.services import admin_auth, commercial_analytics, configuration_store, estimate_store, temp_storage
from app.services.lead_requests import manufacturing_database_reserve, manufacturing_limit_supported, preview_enabled
from app.services.private_sqlite import bound_report_queries, private_sqlite
from app.services.profile_repository import MAX_PROFILE_STORAGE_BYTES, storage_counts
from app.services.upload_validation import MAX_UPLOAD_SIZE_BYTES

STORAGE_ERRORS = (OSError, sqlite3.Error, ValueError)
TEMP_SCAN_LIMIT = 128
WORKSPACE_NAME = re.compile(re.escape(temp_storage.PREFIX) + r"[a-z0-9_]{8}")


def sqlite_report(directory, filename, version, budget, volume_for, details=None):
    if directory is None:
        return {"status": "disabled", "budget_bytes": budget}
    result = {"status": "unavailable", "budget_bytes": budget}

    def file_metrics(descriptor, sizes):
        result.update(volume=volume_for(descriptor), main_bytes=sizes.get(""),
                      journal_bytes=sum(size for suffix, size in sizes.items() if suffix))

    try:
        with private_sqlite(directory, filename, readonly=True, timeout=0.025, inspect_files=file_metrics) as db:
            bound_report_queries(db)
            db.execute("BEGIN")
            if db.execute("PRAGMA user_version").fetchone()[0] != version:
                return result
            page_size = db.execute("PRAGMA page_size").fetchone()[0]
            pages = db.execute("PRAGMA page_count").fetchone()[0]
            reusable = db.execute("PRAGMA freelist_count").fetchone()[0]
            metrics = details(db) if details else {}
            result.update(status="available", page_size=page_size, allocated_page_bytes=page_size * pages,
                          free_page_bytes=page_size * reusable, **metrics)
    except STORAGE_ERRORS:
        pass
    return result


def commercial_metrics(db, now):
    files, size = db.execute("SELECT COUNT(*), COALESCE(SUM(size_bytes),0) FROM manufacturing_files").fetchone()
    requests = db.execute("SELECT COUNT(*) FROM lead_requests").fetchone()[0]
    eligible = {
        label: db.execute(f"SELECT COUNT(*) FROM {table} source WHERE {predicate}", (now,)).fetchone()[0]
        for label, table, predicate in (
            ("snapshots", "estimate_snapshots", "source.expires_at <= ?"),
            ("requests", "lead_requests", estimate_store.expired_source_filter("lead_requests")),
            ("manufacturing_files", "manufacturing_files", estimate_store.expired_source_filter("manufacturing_files")),
        )
    }
    return {"manufacturing_files": files, "manufacturing_bytes": size, "requests": requests, "eligible": eligible}


def configuration_metrics(db, managed):
    revisions, audit = db.execute("SELECT (SELECT COUNT(*) FROM revision), (SELECT COUNT(*) FROM audit)").fetchone()
    return {"revisions": {"used": revisions, "limit": configuration_store.MAX_REVISIONS},
            "audit": {"used": audit, "limit": configuration_store.MAX_AUDIT_RECORDS},
            "profile_usage": storage_counts(db) if managed else None}


def temp_report(project_root, volume_for):
    buckets = {}
    for bucket in temp_storage.BUCKETS:
        try:
            with temp_storage._root(project_root, bucket) as (descriptor, _), os.scandir(descriptor) as entries:
                entries = list(islice(entries, TEMP_SCAN_LIMIT + 1))
                buckets[bucket] = {
                    "status": "available", "volume": volume_for(descriptor),
                    "workspace_count": sum(bool(WORKSPACE_NAME.fullmatch(entry.name)) and entry.is_dir(follow_symlinks=False)
                                           for entry in entries[:TEMP_SCAN_LIMIT]),
                    "partial": len(entries) > TEMP_SCAN_LIMIT,
                }
        except STORAGE_ERRORS:
            buckets[bucket] = {"status": "unavailable"}
    return buckets


def storage_inventory(admin, configuration, features, project_root, environment, now):
    devices = {}
    volumes = {}

    def volume_for(descriptor):
        try:
            device = os.fstat(descriptor).st_dev
            if device not in devices:
                stats = os.fstatvfs(descriptor)
                label = f"volume-{len(devices) + 1}"
                devices[device] = label
                volumes[label] = {"available_bytes": stats.f_bavail * stats.f_frsize}
            return devices[device]
        except OSError:
            return None

    managed = bool(configuration and configuration.profile_management)
    configuration_budget = configuration_store.PROFILE_PAGE_BUDGET if managed else configuration_store.PAGE_BUDGET
    stores = {
        "authentication": sqlite_report(admin.directory, admin_auth.DATABASE, admin_auth.SCHEMA_VERSION,
                                        admin_auth.DATABASE_LIMIT_BYTES, volume_for),
        "configuration": sqlite_report(configuration.directory if configuration else None, configuration_store.DATABASE,
                                       configuration_store.PROFILE_SCHEMA_VERSION if managed else configuration_store.SCHEMA_VERSION,
                                       configuration_budget, volume_for, lambda db: configuration_metrics(db, managed)),
        "commercial": sqlite_report(features.storage_dir, estimate_store.DATABASE, estimate_store.SCHEMA_VERSION,
                                    features.max_database_bytes, volume_for, lambda db: commercial_metrics(db, now)),
        "analytics": sqlite_report(features.analytics_storage_dir, commercial_analytics.DATABASE, commercial_analytics.SCHEMA_VERSION,
                                   features.analytics_max_database_bytes, volume_for, lambda db: {
                                       "expired_events": db.execute("SELECT COUNT(*) FROM analytics_events WHERE occurred_at < ?",
                                                                    (now - features.analytics_retention_seconds,)).fetchone()[0],
                                   }),
    }
    commercial = stores["commercial"]
    configuration_info = stores["configuration"]
    profile_usage = configuration_info.pop("profile_usage", None) or {}
    compatible = manufacturing_limit_supported(features)
    capture = "eligible"
    if environment != "development" or not preview_enabled(features):
        capture = "gated"
    elif not compatible:
        capture = "incompatible"
    elif commercial["status"] != "available":
        capture = "unavailable"
    elif (commercial["manufacturing_bytes"] >= features.max_manufacturing_bytes
          or commercial["requests"] >= features.max_requests
          or commercial["allocated_page_bytes"] > features.max_database_bytes
          or commercial["allocated_page_bytes"] - commercial["free_page_bytes"] + 16384 > features.max_database_bytes):
        capture = "full"
    return {
        "environment": environment, "stores": stores, "volumes": volumes,
        "profiles": {"status": configuration_info["status"] if managed else "disabled",
                     "budget_bytes": MAX_PROFILE_STORAGE_BYTES,
                     "bytes": profile_usage.get("bytes"),
                     "versions": {"used": profile_usage["versions"], "limit": profile_usage["max_versions"]} if profile_usage else None,
                     "qualifications": {"used": profile_usage["tests"], "limit": profile_usage["max_tests"]} if profile_usage else None},
        "manufacturing": {
            "status": commercial["status"], "bytes": commercial.get("manufacturing_bytes"),
            "files": commercial.get("manufacturing_files"), "budget_bytes": features.max_manufacturing_bytes,
            "max_upload_bytes": MAX_UPLOAD_SIZE_BYTES, "upload_compatible": compatible,
            "minimum_database_bytes": manufacturing_database_reserve(),
            "capture": capture,
        },
        "temporary": temp_report(project_root, volume_for),
        "effective": {
            "estimate_retention_seconds": features.retention_seconds,
            "request_retention_seconds": features.request_retention_seconds,
            "manufacturing_retention_seconds": features.manufacturing_retention_seconds,
            "manufacturing_bytes": features.max_manufacturing_bytes,
            "commercial_database_bytes": features.max_database_bytes,
            "commercial_cleanup_interval_seconds": features.cleanup_interval_seconds,
            "commercial_cleanup_batch_size": features.cleanup_batch_size,
            "analytics_retention_seconds": features.analytics_retention_seconds,
            "analytics_database_bytes": features.analytics_max_database_bytes,
            "temporary_retention_seconds": temp_storage.TEMP_FILE_RETENTION_SECONDS,
            "temporary_cleanup_interval_seconds": temp_storage.TEMP_CLEANUP_INTERVAL_SECONDS,
        },
        "cleanup": {"commercial": estimate_store.last_snapshot_cleanup, "temporary": temp_storage.last_recovery},
        "backup": "unknown",
    }
