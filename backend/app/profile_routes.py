"""Protected bounded OrcaSlicer profile operations."""

from base64 import b64decode
from binascii import Error as Base64Error
from threading import BoundedSemaphore
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request, Response
from pydantic import Field
from starlette.concurrency import run_in_threadpool

from app.admin_routes import AdminDenied
from app.configuration_routes import Identifier, body, invoke
from app.services.configuration_models import MachineKey, MaterialKey, MAX_PROFILE_BYTES, ProfileName, SettingsModel
from app.services.managed_profiles import ProfileManagement
from app.services.processing import processing_capacity, run_processing

MAX_BASE64_BYTES = 4 * ((MAX_PROFILE_BYTES + 2) // 3)
MAX_UPLOAD_REQUEST_BYTES = MAX_BASE64_BYTES + 2048
profile_input_slots = BoundedSemaphore(2)


class ProfileUpload(SettingsModel):
    category: Literal["printers", "filaments", "processes"]
    filename: ProfileName
    contents: Annotated[str, Field(min_length=4, max_length=MAX_BASE64_BYTES)]


class CalibrationRequest(SettingsModel):
    token: Identifier
    machine: MachineKey
    material: MaterialKey
    quality: MachineKey


def profile_router(store, require_session, require_mutation):
    router = APIRouter(prefix="/profiles")
    management = ProfileManagement(store) if store is not None and store.profile_management else None

    def enabled():
        if management is None:
            raise AdminDenied(404, "Managed profiles are disabled.")
        return management

    @router.get("", dependencies=[Depends(require_session)])
    def inventory():
        return invoke(enabled().inventory)

    async def upload(request, operation):
        if not profile_input_slots.acquire(blocking=False):
            raise AdminDenied(503, "Profile validation is busy. Please try again shortly.", retry=5)
        try:
            data = await body(request, ProfileUpload, MAX_UPLOAD_REQUEST_BYTES)
            try:
                raw = b64decode(data.contents, validate=True)
            except (Base64Error, ValueError):
                raise AdminDenied(422, "Profile contents are not a valid JSON file upload.") from None
            if len(raw) > MAX_PROFILE_BYTES:
                raise AdminDenied(413, "Profile JSON must be no larger than 256 KiB.")
            # Keep the capacity reservation until the worker actually finishes.
            return await run_in_threadpool(invoke, operation, data.category, data.filename, raw)
        finally:
            profile_input_slots.release()

    @router.post("/preview", dependencies=[Depends(require_mutation)])
    async def preview(request: Request):
        return await upload(request, enabled().preview)

    @router.post("", dependencies=[Depends(require_mutation)])
    async def install(request: Request):
        return await upload(request, enabled().install)

    @router.get("/{identifier}/export", dependencies=[Depends(require_session)])
    def original(identifier: Identifier):
        operation = enabled().export

        def download():
            filename, contents = operation(identifier)
            return Response(contents, media_type="application/json", headers={
                "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
                "Content-Disposition": f'attachment; filename="{filename}"',
            })

        return invoke(download)

    @router.post("/{identifier}/retire", dependencies=[Depends(require_mutation)])
    def retire(identifier: Identifier):
        return invoke(enabled().retire, identifier)

    @router.post("/test", dependencies=[Depends(require_mutation)])
    async def calibrate(request: Request):
        operation = enabled().calibrate
        data = await body(request, CalibrationRequest, 2048)
        lease = processing_capacity.admit()
        if lease is None:
            raise AdminDenied(503, "The server is busy processing another model. Please try again shortly.", retry=5)
        try:
            request.scope["processing_lease"] = lease
            return await run_processing(request, invoke, operation, data.token, data.machine, data.material, data.quality)
        finally:
            lease.finish_request()

    return router
