"""Bounded first-party event counts. Never import or persist commercial payloads here."""

from contextlib import contextmanager
import hashlib
import logging
import os
import re
import sqlite3
import time

from app.services.campaign_attribution import MAX_CAMPAIGN_COMBINATIONS, VALUE, approved_campaign
from app.services.private_sqlite import bound_report_queries, private_sqlite


DATABASE = "analytics.sqlite3"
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
    def connect(self, *, write=False, reporting=False):
        if (write or not reporting) and not available(self.settings):
            raise ValueError("Analytics preview is unavailable.")
        path = self.settings.analytics_storage_dir
        commercial = self.settings.storage_dir
        if path is None or path == path.parent or (commercial and (path.is_relative_to(commercial) or commercial.is_relative_to(path))):
            raise ValueError("Analytics requires independent private storage.")
        with private_sqlite(path, DATABASE, timeout=0.025, readonly=not write) as db:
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
        counts = dict.fromkeys(EVENTS, 0)
        groups = []
        interval = (max(start, cutoff), end)
        # A read transaction gives totals and campaign groups the same snapshot.
        with self.connect(reporting=True) as db:
            bound_report_queries(db)
            db.execute("BEGIN")
            for event, count in db.execute(
                "SELECT event,COUNT(*) FROM analytics_events WHERE occurred_at>=? AND occurred_at<? "
                "GROUP BY event", interval,
            ):
                if event in counts:
                    counts[event] = count
            if by_campaign:
                counters = ",".join("SUM(event=?)" for _ in EVENTS)
                groups = db.execute(
                    f"SELECT source,medium,campaign,{counters} FROM analytics_events "
                    "WHERE occurred_at>=? AND occurred_at<? GROUP BY source,medium,campaign "
                    "ORDER BY (source='' AND medium='' AND campaign='') DESC, COUNT(*) DESC, source,medium,campaign LIMIT ?",
                    (*EVENTS, *interval, MAX_CAMPAIGN_COMBINATIONS + 2),
                ).fetchall()
        campaigns = []
        named = 0
        truncated = False
        for source, medium, campaign, *values in groups:
            dimensions = (source, medium, campaign)
            if any(dimensions):
                if not source or not all(isinstance(part, str) and (not part or VALUE.fullmatch(part)) for part in dimensions):
                    truncated = True
                    continue
                named += 1
                if named > MAX_CAMPAIGN_COMBINATIONS:
                    truncated = True
                    continue
            group = dict(zip(EVENTS, values))
            campaigns.append({"source": source or None, "medium": medium or None, "campaign": campaign or None,
                              "counts": group, "ratios": ratios(group)})
        return {
            "version": SCHEMA_VERSION, "from": start, "to_exclusive": end,
            "retained_from": cutoff, "counts": counts, "ratios": ratios(counts),
            **({"campaigns": campaigns} if by_campaign else {}),
            **({"campaigns_truncated": True} if truncated else {}),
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
