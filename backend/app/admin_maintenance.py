"""Protected storage, runtime security and sanitized configuration audit reads."""

from contextlib import contextmanager
import time

from fastapi import APIRouter, Depends, Request

from app.admin_operations import READ_SLOTS, commercial_availability, safe_time
from app.admin_routes import AdminDenied, admin_response
from app.configuration_routes import pagination
from app.services import admin_auth, configuration_store
from app.services.geometry_validation import MAX_STL_TRIANGLES
from app.services.input_validation import MAX_QUANTITY
from app.services.private_sqlite import bound_report_queries, private_sqlite
from app.services.processing import MAX_CONCURRENT_PROCESSING_JOBS
from app.services.slicer_process import SLICER_TIMEOUT_SECONDS
from app.services.storage_inventory import STORAGE_ERRORS, storage_inventory
from app.services.upload_validation import MAX_REQUEST_SIZE_BYTES, MAX_UPLOAD_SIZE_BYTES

AUDIT_ACTIONS = frozenset({
    "bootstrap", "draft_create", "draft_import", "draft_update", "draft_discard", "draft_validate",
    "activate", "rollback", "profile_install", "profile_test", "profile_retire",
})
AUDIT_ACTORS = frozenset({"administrator", "operator"})


@contextmanager
def report_slot():
    if not READ_SLOTS.acquire(blocking=False):
        raise AdminDenied(503, "Operational reporting is busy. Try again shortly.", retry=5)
    try:
        yield
    finally:
        READ_SLOTS.release()


def session_counts(store):
    try:
        with store.connect(readonly=True) as db:
            now = int(store.clock())
            row = db.execute("SELECT COUNT(*) FILTER (WHERE expires > ?), COUNT(*) FILTER (WHERE expires <= ?) FROM session",
                             (now, now)).fetchone()
        return {"active": row[0], "expired": row[1]}
    except STORAGE_ERRORS:
        return None


def audit_history(store, offset, limit):
    if store is None:
        return {"status": "disabled", "events": [], "next_offset": None}
    expected = configuration_store.PROFILE_SCHEMA_VERSION if store.profile_management else configuration_store.SCHEMA_VERSION
    try:
        with private_sqlite(store.directory, configuration_store.DATABASE, readonly=True, timeout=0.025) as db:
            bound_report_queries(db)
            db.execute("BEGIN")
            if db.execute("PRAGMA user_version").fetchone()[0] != expected:
                raise ValueError("Unsupported configuration storage schema.")
            rows = db.execute("SELECT id,action,actor,at FROM audit ORDER BY id DESC LIMIT ? OFFSET ?",
                              (limit + 1, offset)).fetchall()
    except STORAGE_ERRORS:
        return {"status": "unavailable", "events": [], "next_offset": None}
    return {
        "status": "available",
        "events": [{"sequence": identifier, "action": action if action in AUDIT_ACTIONS else "unknown",
                    "actor": actor if actor in AUDIT_ACTORS else "unknown", "at": safe_time(at)}
                   for identifier, action, actor, at in rows[:limit]],
        "next_offset": offset + limit if len(rows) > limit else None,
    }


def maintenance_router(settings, store, configuration, get_features, get_root, environment, require_session):
    router = APIRouter(dependencies=[Depends(require_session)])

    @router.get("/storage")
    def storage():
        with report_slot():
            return admin_response(storage_inventory(
                settings, configuration, get_features(), get_root(), environment, int(time.time())))

    @router.get("/security")
    def security():
        with report_slot():
            return admin_response({
                "environment": environment,
                "administration": {"enabled": True, "mechanism": "single_operator_password", "secure_cookie": settings.secure,
                                   "http_only": True, "same_site": "strict", "csrf": True, "mutation_origin_check": True,
                                   "session_seconds": admin_auth.SESSION_SECONDS, "session_limit": admin_auth.SESSION_LIMIT,
                                   "login_attempts": admin_auth.LOGIN_LIMIT, "login_window_seconds": admin_auth.LOGIN_WINDOW,
                                   "sessions": session_counts(store)},
                "limits": {"upload_bytes": MAX_UPLOAD_SIZE_BYTES, "request_bytes": MAX_REQUEST_SIZE_BYTES,
                           "triangles": MAX_STL_TRIANGLES, "quantity": MAX_QUANTITY,
                           "processing_slots": MAX_CONCURRENT_PROCESSING_JOBS, "slicer_timeout_seconds": SLICER_TIMEOUT_SECONDS},
                "features": commercial_availability(get_features(), environment),
                "deployment_verification": "unknown",
            })

    @router.get("/security/audit")
    def audit(request: Request):
        offset = pagination(request, "offset", 0, 0, configuration_store.MAX_AUDIT_RECORDS)
        limit = pagination(request, "limit", 20, 1, 50)
        with report_slot():
            return admin_response(audit_history(configuration, offset, limit))

    return router
