"""Protected revision API with explicit models and bounded private JSON."""

import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from pydantic import StringConstraints
from starlette.concurrency import run_in_threadpool

from app.admin_routes import AdminDenied, admin_response
from app.services.configuration_models import (
    Configuration, ConfigurationExport, ConfigurationInvalid, SettingsModel, strict_json,
)
from app.services.configuration_store import (
    Comparison, ConfigurationConflict, ConfigurationEditorState, ConfigurationState, ConfigurationUnavailable,
    DraftInfo, History, RevisionInfo, MAX_AUDIT_RECORDS, MAX_REVISIONS,
)

MAX_REQUEST_BYTES = 128 * 1024
Identifier = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{32}$")]
Description = Annotated[str, StringConstraints(max_length=240, pattern=r"^[^\x00-\x1f\x7f]*$")]


class NewDraft(SettingsModel):
    active_id: Identifier
    description: Description = ""


class UpdateDraft(SettingsModel):
    token: Identifier
    configuration: Configuration
    description: Description = ""
    structured: bool = False


class DraftAction(SettingsModel):
    token: Identifier


class ImportDraft(NewDraft):
    document: ConfigurationExport


class Rollback(NewDraft):
    revision_id: Identifier


async def body(request, model, limit=MAX_REQUEST_BYTES):
    if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/json":
        raise AdminDenied(415, "Configuration requests require JSON.")
    contents = bytearray()
    async for chunk in request.stream():
        if len(contents) + len(chunk) > limit:
            raise AdminDenied(413, "Configuration request exceeds its size limit.")
        contents.extend(chunk)
    try:
        return model.model_validate(strict_json(contents))
    except (ValueError, RecursionError):
        raise AdminDenied(422, "Invalid configuration request. Check the document format and fields.") from None


def invoke(operation, *args):
    try:
        result = operation(*args)
        if result is None:
            return admin_response(status=204)
        if isinstance(result, Response):
            return result
        return admin_response(result if isinstance(result, dict) else result.model_dump(mode="json"))
    except ConfigurationConflict as error:
        raise AdminDenied(409, str(error)) from None
    except ConfigurationInvalid as error:
        raise AdminDenied(422, str(error)) from None
    except ConfigurationUnavailable as error:
        raise AdminDenied(503, str(error)) from None
    except (OSError, sqlite3.Error, ValueError, TypeError, KeyError, RecursionError):
        raise AdminDenied(503, "Configuration storage is temporarily unavailable.") from None


def pagination(request, key, default, minimum, maximum):
    values = request.query_params.getlist(key)
    if not values:
        return default
    if len(values) != 1 or not values[0].isascii() or not values[0].isdecimal() or len(values[0]) > 4:
        raise AdminDenied(422, "Invalid configuration pagination.")
    value = int(values[0])
    if not minimum <= value <= maximum:
        raise AdminDenied(422, "Invalid configuration pagination.")
    return value


def configuration_router(store, require_session, require_mutation):
    router = APIRouter(prefix="/configuration", include_in_schema=False)
    from app.profile_routes import profile_router

    router.include_router(profile_router(store, require_session, require_mutation))

    def enabled():
        if store is None:
            raise AdminDenied(404, "Configuration management is disabled.")
        return store

    @router.get("", response_model=ConfigurationState | ConfigurationEditorState, dependencies=[Depends(require_session)])
    def state(editor: bool = False):
        return invoke(enabled().state, editor)

    @router.get("/active", response_model=RevisionInfo, dependencies=[Depends(require_session)])
    def active():
        return invoke(enabled().active_info)

    @router.get("/history", response_model=History, dependencies=[Depends(require_session)])
    def history(request: Request):
        return invoke(enabled().history, pagination(request, "offset", 0, 0, MAX_REVISIONS),
                      pagination(request, "audit_offset", 0, 0, MAX_AUDIT_RECORDS), pagination(request, "limit", 20, 1, 50))

    @router.get("/export", response_model=ConfigurationExport, dependencies=[Depends(require_session)])
    def export(request: Request):
        revision = request.query_params.get("revision")
        if revision is not None and (len(revision) != 32 or any(char not in "0123456789abcdef" for char in revision)):
            raise AdminDenied(422, "Invalid revision identifier.")
        return invoke(enabled().export, revision)

    @router.get("/compare", response_model=Comparison, dependencies=[Depends(require_session)])
    def compare(request: Request):
        token = request.query_params.get("draft")
        if token is None or len(token) != 32 or any(char not in "0123456789abcdef" for char in token):
            raise AdminDenied(422, "Invalid draft token.")
        return invoke(enabled().compare, token)

    @router.post("/draft", response_model=DraftInfo, dependencies=[Depends(require_mutation)])
    async def create(request: Request):
        operation = enabled().new_draft
        data = await body(request, NewDraft)
        return await run_in_threadpool(invoke, operation, data.active_id, data.description)

    @router.put("/draft", response_model=DraftInfo, dependencies=[Depends(require_mutation)])
    async def update(request: Request):
        operation = enabled().update_draft
        data = await body(request, UpdateDraft)
        return await run_in_threadpool(invoke, operation, data.token, data.configuration, data.description, data.structured)

    @router.post("/discard", status_code=204, dependencies=[Depends(require_mutation)])
    async def discard(request: Request):
        operation = enabled().discard
        data = await body(request, DraftAction)
        return await run_in_threadpool(invoke, operation, data.token)

    @router.post("/validate", response_model=DraftInfo, dependencies=[Depends(require_mutation)])
    async def validate(request: Request):
        operation = enabled().validate_draft
        data = await body(request, DraftAction)
        return await run_in_threadpool(invoke, operation, data.token)

    @router.post("/activate", response_model=RevisionInfo, dependencies=[Depends(require_mutation)])
    async def activate(request: Request):
        operation = enabled().activate_draft
        data = await body(request, DraftAction)
        return await run_in_threadpool(invoke, operation, data.token)

    @router.post("/rollback", response_model=RevisionInfo, dependencies=[Depends(require_mutation)])
    async def rollback(request: Request):
        operation = enabled().rollback
        data = await body(request, Rollback)
        return await run_in_threadpool(invoke, operation, data.active_id, data.revision_id, data.description)

    @router.post("/import", response_model=DraftInfo, dependencies=[Depends(require_mutation)])
    async def import_draft(request: Request):
        operation = enabled().new_draft
        data = await body(request, ImportDraft)
        return await run_in_threadpool(invoke, operation, data.active_id, data.description, data.document)

    return router
