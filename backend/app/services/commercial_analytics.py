"""Bounded first-party event counts. Never import or persist commercial payloads here."""

from contextlib import contextmanager
import hashlib
import logging
import os
import re
import sqlite3
import time

from app.services.campaign_attribution import approved_campaign
from app.services.private_sqlite import private_sqlite


SCHEMA_VERSION = 1
BROWSER_EVENTS = ("application_visit", "model_upload_started")
EVENTS = (
    *BROWSER_EVENTS, "analysis_completed", "estimate_requested", "estimate_succeeded",
    "estimate_failed", "estimate_manual_review", "email_estimate_requested", "manufacturing_quote_requested",
    "crm_lead_confirmed", "crm_opportunity_confirmed", "email_accepted_by_odoo",
)
ESTIMATE_OUTCOMES = ("estimate_succeeded", "estimate_failed", "estimate_manual_review")
OPERATION = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}")
logger = logging.getLogger(__name__)


def available(settings):
    return (os.getenv("APP_ENV", "development") == "development"
            and settings.analytics and settings.analytics_storage_dir is not None)


def opted_in_operation(settings, headers):
    if not available(settings):
        return None
    values = headers.getlist("x-quote-measurement")
    return values[0] if len(values) == 1 and OPERATION.fullmatch(values[0]) else None


class AnalyticsStore:
    def __init__(self, settings):
        self.settings = settings

    @contextmanager
    def connect(self, *, write=False):
        if not available(self.settings):
            raise ValueError("Analytics preview is unavailable.")
        path = self.settings.analytics_storage_dir
        commercial = self.settings.storage_dir
        if path == path.parent or (commercial and (path.is_relative_to(commercial) or commercial.is_relative_to(path))):
            raise ValueError("Analytics requires independent private storage.")
        with private_sqlite(path, "analytics.sqlite3", timeout=0.025, readonly=not write) as db:
            if not write:
                if db.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:
                    raise ValueError("Unsupported analytics schema version.")
                yield db
                return
            maximum = self.settings.analytics_max_database_bytes // db.execute("PRAGMA page_size").fetchone()[0]
            if db.execute(f"PRAGMA max_page_count={maximum}").fetchone()[0] > maximum:
                raise ValueError("Analytics database exceeds its page budget.")
            db.execute("PRAGMA secure_delete=ON")
            db.execute("BEGIN IMMEDIATE")
            try:
                version = db.execute("PRAGMA user_version").fetchone()[0]
                if version == 0:
                    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table'").fetchone():
                        raise ValueError("Unrecognized analytics database.")
                    db.execute("CREATE TABLE analytics_events (identity BLOB PRIMARY KEY, occurred_at INTEGER NOT NULL,"
                               "event TEXT NOT NULL, source TEXT NOT NULL, medium TEXT NOT NULL, campaign TEXT NOT NULL)")
                    db.execute("CREATE INDEX analytics_time ON analytics_events(occurred_at)")
                    db.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
                elif version != SCHEMA_VERSION:
                    raise ValueError("Unsupported analytics schema version.")
                yield db
                db.commit()
            except BaseException:
                db.rollback()
                raise

    def prune(self, now=None):
        now = int(time.time()) if now is None else int(now)
        with self.connect(write=True) as db:
            return self._prune(db, now)

    def _prune(self, db, now):
        return db.execute(
            "DELETE FROM analytics_events WHERE rowid IN (SELECT rowid FROM analytics_events WHERE occurred_at<? "
            "ORDER BY occurred_at LIMIT 256)", (now - self.settings.analytics_retention_seconds,),
        ).rowcount

    def record(self, events, identity, campaign=None, *, now=None):
        now = int(time.time()) if now is None else int(now)
        if not events or any(event not in EVENTS for event in events):
            raise ValueError("Unknown analytics event.")
        campaign = approved_campaign(self.settings, campaign) or {}
        dimensions = tuple(campaign.get(field, "") for field in ("utm_source", "utm_medium", "utm_campaign"))
        with self.connect(write=True) as db:
            self._prune(db, now)
            for event in events:
                bucket = "estimate_outcome" if event in ESTIMATE_OUTCOMES else event
                key = hashlib.sha256(f"v1:{bucket}:{identity}".encode()).digest()
                db.execute("INSERT INTO analytics_events VALUES (?,?,?,?,?,?) ON CONFLICT(identity) DO NOTHING",
                           (key, now, event, *dimensions))

    def report(self, start, end, *, by_campaign=False, now=None):
        if start >= end:
            raise ValueError("Invalid reporting interval.")
        now = int(time.time()) if now is None else int(now)
        cutoff = now - self.settings.analytics_retention_seconds
        with self.connect() as db:
            rows = db.execute(
                "SELECT event,source,medium,campaign,COUNT(*) FROM analytics_events "
                "WHERE occurred_at>=? AND occurred_at<? GROUP BY event,source,medium,campaign "
                "ORDER BY source,medium,campaign,event", (max(start, cutoff), end),
            ).fetchall()
        counts = dict.fromkeys(EVENTS, 0)
        groups = {}
        for event, source, medium, campaign, count in rows:
            counts[event] += count
            if by_campaign:
                groups.setdefault((source, medium, campaign), dict.fromkeys(EVENTS, 0))[event] += count
        return {
            "version": SCHEMA_VERSION, "from": start, "to_exclusive": end,
            "retained_from": cutoff, "counts": counts, "ratios": ratios(counts),
            **({"campaigns": [
                {"source": key[0] or None, "medium": key[1] or None, "campaign": key[2] or None,
                 "counts": group, "ratios": ratios(group)} for key, group in groups.items()
            ]} if by_campaign else {}),
        }


def ratios(counts):
    pairs = {
        "successful_estimates_per_request": ("estimate_succeeded", "estimate_requested"),
        "email_estimate_requests_per_success": ("email_estimate_requested", "estimate_succeeded"),
        "manufacturing_requests_per_success": ("manufacturing_quote_requested", "estimate_succeeded"),
    }
    return {name: counts[numerator] / counts[denominator] if counts[denominator] else None
            for name, (numerator, denominator) in pairs.items()}


def record(settings, events, identity, campaign=None):
    if identity is not None and available(settings):
        try:
            AnalyticsStore(settings).record(events, identity, campaign)
        except Exception:
            logger.warning("Commercial analytics storage is unavailable.")
