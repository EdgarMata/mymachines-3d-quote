"""Same-origin administrator endpoints with a shared authorization dependency."""

import hmac
import json
import re
import sqlite3

from fastapi import APIRouter, Depends, Request
from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse, Response

from app.services.admin_auth import (
    AdminStore, HASH_SLOTS, SESSION_SECONDS, csrf_token, password_bytes, password_hash,
)

LOGIN_BODY_LIMIT = 2048  # Includes JSON escaping of a 256-byte password.
STORAGE_ERRORS = (OSError, sqlite3.Error, ValueError)


class AdminDenied(Exception):
    def __init__(self, status, message, retry=None):
        self.status = status
        self.message = message
        self.retry = retry


def admin_response(data=None, *, status=200, retry=None):
    headers = {"Cache-Control": "no-store"}
    if retry is not None:
        headers["Retry-After"] = str(retry)
    if status == 204:
        return Response(status_code=status, headers=headers)
    return JSONResponse(data, status_code=status, headers=headers)


async def denied_response(request, error):
    return admin_response({"detail": error.message}, status=error.status, retry=error.retry)


def same_origin(request, settings):
    if request.headers.getlist("origin") != [settings.origin]:
        raise AdminDenied(403, "Request could not be verified.")


async def read_password(request):
    if request.headers.get("content-type", "").partition(";")[0].strip().lower() != "application/json":
        raise AdminDenied(400, "Invalid sign-in request.")
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > LOGIN_BODY_LIMIT:
            raise AdminDenied(413, "Invalid sign-in request.")
        data.extend(chunk)
    try:
        payload = json.loads(data)
    except (ValueError, RecursionError):
        raise AdminDenied(400, "Invalid sign-in request.") from None
    if not isinstance(payload, dict) or payload.keys() != {"password"}:
        raise AdminDenied(400, "Invalid sign-in request.")
    return password_bytes(payload["password"])


def authenticate(store, password, previous):
    credentials, retry = store.begin_login()
    if retry:
        raise AdminDenied(429, "Too many sign-in attempts. Try again shortly.", retry)
    if credentials is None:
        raise AdminDenied(404, "Administration is unavailable.")
    if not HASH_SLOTS.acquire(blocking=False):
        raise AdminDenied(429, "Too many sign-in attempts. Try again shortly.", 1)
    try:
        matches = hmac.compare_digest(password_hash(password, credentials[0]), credentials[1])
    finally:
        HASH_SLOTS.release()
    token = store.issue_session(credentials, previous) if matches and password else None
    if token is None:
        raise AdminDenied(401, "Sign-in failed.")
    return token


def admin_router(settings, commercial_options, *, store=None, configuration=None, operational_features=None,
                 environment="development", storage_root=None):
    """Use require_session for protected reads and require_mutation for authenticated writes."""
    router = APIRouter(prefix="/admin", include_in_schema=False)
    store = (store or AdminStore(settings.directory)) if settings else None

    def available(request: Request):
        if settings is not None and settings.secure and request.scope["scheme"] != "https":
            # Use ASGI transport metadata. Only the server's trusted proxy
            # configuration may interpret a forwarded scheme.
            raise AdminDenied(403, "Request could not be verified.")
        try:
            if store is not None and store.provisioned():
                return
        except STORAGE_ERRORS:
            raise AdminDenied(503, "Administration is temporarily unavailable.") from None
        raise AdminDenied(404, "Administration is unavailable.")

    def require_session(request: Request, _=Depends(available)):
        token = request.cookies.get(settings.cookie)
        try:
            if store.valid_session(token):
                return token
        except STORAGE_ERRORS:
            raise AdminDenied(503, "Administration is temporarily unavailable.") from None
        raise AdminDenied(401, "Sign-in required.")

    def require_mutation(request: Request, token=Depends(require_session)):
        same_origin(request, settings)
        values = request.headers.getlist("x-admin-csrf")
        if (len(values) != 1 or not re.fullmatch(r"[a-f0-9]{64}", values[0])
                or not hmac.compare_digest(values[0], csrf_token(token))):
            raise AdminDenied(403, "Request could not be verified.")
        return token

    @router.get("/session")
    def session(token=Depends(require_session)):
        return admin_response({"csrf_token": csrf_token(token)})

    @router.post("/login")
    async def login(request: Request, _=Depends(available)):
        same_origin(request, settings)
        password = await read_password(request)
        try:
            token = await run_in_threadpool(authenticate, store, password, request.cookies.get(settings.cookie))
        except STORAGE_ERRORS:
            raise AdminDenied(503, "Administration is temporarily unavailable.") from None
        response = admin_response({"csrf_token": csrf_token(token)})
        response.set_cookie(settings.cookie, token, max_age=SESSION_SECONDS, httponly=True,
                            secure=settings.secure, samesite="strict", path="/")
        return response

    @router.post("/logout")
    def logout(token=Depends(require_mutation)):
        try:
            store.logout(token)
        except STORAGE_ERRORS:
            raise AdminDenied(503, "Administration is temporarily unavailable.") from None
        response = admin_response(status=204)
        response.delete_cookie(settings.cookie, secure=settings.secure, httponly=True, samesite="strict", path="/")
        return response

    @router.get("/dashboard")
    def dashboard(_=Depends(require_session)):
        options = commercial_options()
        return admin_response({
            "quote_api": "responding",
            "commercial_features": {
                key: options[key]
                for key in ("email_estimate", "manufacturing_quote", "analytics", "campaign_attribution")
            },
        })

    from app.configuration_routes import configuration_router

    router.include_router(configuration_router(configuration, require_session, require_mutation))
    if operational_features is not None:
        from app.admin_operations import operational_router

        router.include_router(operational_router(
            operational_features, environment, settings.origin if settings else None, require_session))
        if storage_root is not None:
            from app.admin_maintenance import maintenance_router

            router.include_router(maintenance_router(settings, store, configuration, operational_features,
                                                     storage_root, environment, require_session))
    return router
