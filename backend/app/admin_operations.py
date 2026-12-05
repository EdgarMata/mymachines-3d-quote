"""Protected read-only operational summaries. No worker credentials or RPC."""

import math
import sqlite3
import time
from threading import BoundedSemaphore

from fastapi import APIRouter, Depends, Request

from app.admin_routes import AdminDenied, admin_response
from app.services import commercial_analytics
from app.services.campaign_attribution import campaign_available
from app.services.commercial_features import MAX_ANALYTICS_RETENTION
from app.services.delivery_outbox import FAILURE_CODES, STATUSES
from app.services.email_delivery import EMAIL_TARGETS
from app.services.estimate_store import EstimateStore
from app.services.lead_requests import preview_enabled, public_options

READ_SLOTS = BoundedSemaphore(2)
EVIDENCE_FRESH_SECONDS = 86400
STATUS_KEYS = ("pending", "retry", "retry_due", "active_lease", "expired_lease", "delivered",
               "held", "suppressed", "manual_review", "permanent_failure")


def delivery_queue(db, target, now):
    codes = tuple(sorted(FAILURE_CODES))
    states = (*STATUSES, "suppressed")
    state_parameters = ",".join("?" for _ in states)
    rows = db.execute(
        "SELECT status, COUNT(*), SUM(prepared_payload IS NULL), "
        "SUM(CASE WHEN status='retry' AND next_attempt_at<=? THEN 1 ELSE 0 END), "
        "SUM(CASE WHEN status='leased' AND lease_until>? THEN 1 ELSE 0 END), "
        "MIN(CASE WHEN status='retry' THEN next_attempt_at END), "
        "MAX(CASE WHEN status='delivered' AND receipt IS NOT NULL THEN updated_at END), "
        "SUM(destination IS NOT NULL) "
        f"FROM delivery_events WHERE target=? AND status IN ({state_parameters}) GROUP BY status",
        (now, now, target, *states),
    )
    counts = dict.fromkeys(STATUS_KEYS, 0)
    retry, success, bound = None, None, 0
    for status, total, unprepared, due, active, scheduled, updated, bindings in rows:
        bound += bindings
        if status == "awaiting_integration":
            held = unprepared if target in EMAIL_TARGETS else 0
            counts.update(held=held, pending=total - held)
        elif status == "leased":
            counts.update(active_lease=active, expired_lease=total - active)
        elif status == "retry":
            counts.update(retry=total, retry_due=due)
            retry = safe_time(scheduled)
        else:
            counts[status] = total
            if status == "delivered":
                success = safe_time(updated)
                if success is not None and success > now:
                    success = None
    code_parameters = ",".join("?" for _ in codes)
    failures = db.execute(
        f"SELECT CASE WHEN failure_code IN ({code_parameters}) THEN failure_code ELSE 'other' END AS category, COUNT(*) "
        "FROM delivery_events WHERE target=? AND status IN ('retry','manual_review','permanent_failure') "
        "AND failure_code IS NOT NULL GROUP BY category ORDER BY category",
        (*codes, target),
    ).fetchall()
    return {
        "counts": counts, "failure_categories": dict(failures), "next_retry_at": retry,
        "binding": "recorded" if bound else "unknown", "last_success_at": success,
        "evidence": "unknown" if success is None else "recent" if now - success <= EVIDENCE_FRESH_SECONDS else "stale",
    }


def safe_time(value):
    return int(value) if type(value) in (int, float) and math.isfinite(value) and 0 < value <= 253402300799 else None


def commercial_availability(features, environment):
    options = public_options(features, readonly=True)
    public = {
        "email_estimate": (features.requests, options["email_estimate"]),
        "manufacturing_quote": (features.requests, options["manufacturing_quote"]),
        "analytics": (features.analytics, options["analytics"]),
        "campaign_attribution": (features.campaign_attribution, options["campaign_attribution"]),
    }
    availability = {key: {"requested": requested, "effective": effective,
                          "reason": "development_preview" if effective else "production_gate" if environment != "development"
                          else "deployment_disabled" if not requested else "prerequisites_unavailable"}
                    for key, (requested, effective) in public.items()}
    for key in ("crm_delivery", "transactional_email"):
        availability[key] = {"requested": None, "effective": None, "reason": "private_worker"}
    consent_preview = options["email_estimate"] or options["manufacturing_quote"]
    availability["marketing"] = {"requested": None, "effective": consent_preview,
                                 "reason": "consent_preview" if consent_preview else "release_gate"}
    return availability


def commercial_status(features, environment, now):
    availability = commercial_availability(features, environment)
    queues = None
    status = "unavailable"
    if features.storage_dir is not None:
        try:
            with EstimateStore(features).connect(readonly=True) as db:
                db.execute("BEGIN")
                queues = {target: delivery_queue(db, target, now) for target in ("odoo", *EMAIL_TARGETS)}
            status = "ready"
        except (OSError, sqlite3.Error, ValueError):
            status = "unavailable"
    return {
        "quote_api": "responding", "environment": environment, "features": availability,
        "queue_status": status, "queues": queues, "worker": "unknown", "credentials": "worker_only",
        "destination": "private_binding", "email_profile": "odoo_only",
    }


def interval(request, now):
    fields = request.query_params
    if set(fields) - {"from", "to", "by_campaign"} or any(len(fields.getlist(key)) != 1 for key in fields):
        raise AdminDenied(422, "Provide one reporting interval and one optional campaign grouping.")
    start, end = fields.get("from", ""), fields.get("to", "")
    by_campaign = fields.get("by_campaign", "false")
    if (not all(value.isascii() and value.isdecimal() and len(value) <= 11 for value in (start, end))
            or by_campaign not in {"true", "false"}
            or not 0 < int(end) - int(start) <= MAX_ANALYTICS_RETENTION or int(end) > now + 86400):
        raise AdminDenied(422, "Choose an interval of up to 90 days, ending no later than tomorrow.")
    return int(start), int(end), by_campaign == "true"


def analytics_status(features, environment, start, end, by_campaign, now):
    preview = environment == "development"
    runtime = {
        "measurement": preview and commercial_analytics.available(features),
        "campaign_attribution": preview and campaign_available(features),
        "retention_seconds": features.analytics_retention_seconds,
        "database_bytes": features.analytics_max_database_bytes,
        "campaign_count": len(features.campaign_catalog),
    }
    # The current ledger cannot certify the provenance of a copied preview database.
    if not preview or features.analytics_storage_dir is None:
        return {"status": "unavailable", "runtime": runtime, "report": None}
    try:
        report = commercial_analytics.AnalyticsStore(features).report(start, end, by_campaign=by_campaign, now=now)
    except (OSError, ValueError):
        return {"status": "unavailable", "runtime": runtime, "report": None}
    except sqlite3.OperationalError as error:
        status = "unavailable" if getattr(error, "sqlite_errorcode", None) == sqlite3.SQLITE_CANTOPEN else "failed"
        return {"status": status, "runtime": runtime, "report": None}
    except sqlite3.Error:
        return {"status": "failed", "runtime": runtime, "report": None}
    return {"status": "ready" if any(report["counts"].values()) else "empty", "runtime": runtime, "report": report}


def operational_router(get_features, environment, origin, require_session):
    router = APIRouter()

    @router.get("/integrations", dependencies=[Depends(require_session)])
    def integrations():
        if not READ_SLOTS.acquire(blocking=False):
            raise AdminDenied(503, "Operational reporting is busy. Try again shortly.", retry=5)
        try:
            return admin_response(commercial_status(get_features(), environment, int(time.time())))
        finally:
            READ_SLOTS.release()

    @router.get("/analytics/report", dependencies=[Depends(require_session)])
    def analytics(request: Request):
        now = int(time.time())
        start, end, group = interval(request, now)
        if not READ_SLOTS.acquire(blocking=False):
            raise AdminDenied(503, "Operational reporting is busy. Try again shortly.", retry=5)
        try:
            return admin_response({
                **analytics_status(get_features(), environment, start, end, group, now),
                "application_origin": origin, "environment": environment,
            })
        finally:
            READ_SLOTS.release()

    return router
