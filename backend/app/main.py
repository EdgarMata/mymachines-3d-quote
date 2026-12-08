import os
import tempfile
import sqlite3
import re
from pathlib import Path
from contextlib import asynccontextmanager, contextmanager

from fastapi import APIRouter, FastAPI, File, HTTPException, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError, ResponseValidationError
from fastapi.middleware.cors import CORSMiddleware
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from app.admin_routes import AdminDenied, admin_router, denied_response
from app.api_config import load_api_settings
from app.api_errors import PublicErrorMiddleware, http_error, response_error, validation_error
from app.api_models import (
    AnalyzeResponse, ErrorResponse, EstimateResponse, HealthResponse,
    OptionsResponse, RootResponse, SliceResponse, UploadResponse, CommercialOptions, LeadReceipt,
)

from app.services.admin_auth import load_admin_settings
from app.services.upload_validation import (
    UploadBodyLimitMiddleware,
    validate_stl_upload,
)
from app.services.processing import ProcessingAdmissionMiddleware, run_processing
from app.services.temp_storage import cleanup_lifecycle, workspace
from app.services.slicer_process import SlicerTimeoutError
from app.services.orientation import orient_mesh
from app.services.geometry_validation import load_validated_stl, geometry_summary
from app.services.input_validation import (
    InputValidationError,
    validate_printing_options,
    validate_quantity,
    validate_rotations,
)
from app.services.machine_selector import select_machine
from app.services.pricing import calculate_pricing, load_pricing_config
from app.services.commercial_config import get_commercial_config
from app.services.configuration_store import configured_store
from app.services.commercial_features import load_commercial_features
from app.services import commercial_analytics
from app.services.campaign_attribution import campaign_from_headers
from app.services.estimate_inputs import APP_VERSION, EstimateInputs, current_inputs
from app.services.estimate_store import EstimateStore, snapshot_cleanup_lifecycle, unavailable
from app.services.lead_requests import public_options, preview_enabled, parse_lead, create_lead
from app.services.slicer import slice_stl, validate_slicing_result
from app.services.printing_config import (
    load_printing_config,
)


@asynccontextmanager
async def lifespan(app):
    async with cleanup_lifecycle(PROJECT_ROOT), snapshot_cleanup_lifecycle(commercial_features):
        yield


api_settings = load_api_settings()
commercial_features = load_commercial_features()
configuration_store = configured_store(api_settings.environment)
# Preserve startup validation for JSON-only installations.
if configuration_store is None:
    get_commercial_config()
legacy = APIRouter()
app = FastAPI(
    title="MyMachines 3D Quote API",
    version=APP_VERSION,
    lifespan=lifespan,
    docs_url="/docs" if api_settings.docs else None,
    redoc_url="/redoc" if api_settings.docs else None,
    openapi_url="/openapi.json" if api_settings.docs else None,
    responses={code: {"model": ErrorResponse} for code in (400, 413, 422, 500, 503, 504)},
)
app.add_exception_handler(AdminDenied, denied_response)
app.include_router(admin_router(
    load_admin_settings(api_settings.environment),
    lambda: public_options(commercial_features, readonly=True),
    configuration=configuration_store,
    operational_features=lambda: commercial_features,
    environment=api_settings.environment,
    storage_root=lambda: PROJECT_ROOT,
))
app.add_exception_handler(RequestValidationError, validation_error)
app.add_exception_handler(ResponseValidationError, response_error)
app.add_exception_handler(StarletteHTTPException, http_error)


@app.exception_handler(InputValidationError)
async def invalid_input_handler(request, exc: InputValidationError):
    return JSONResponse(status_code=exc.status_code, content={"detail": str(exc)})


@app.exception_handler(SlicerTimeoutError)
async def slicer_timeout_handler(request, exc: SlicerTimeoutError):
    return JSONResponse(
        status_code=504,
        content={"detail": "Slicing exceeded the allowed processing time. Please try again."},
    )


DEFAULT_PROJECT_ROOT = (
    Path.home()
    / "Projetos"
    / "mymachines-3d-quote"
)

PROJECT_ROOT = Path(
    os.getenv(
        "MYMACHINES_PROJECT_ROOT",
        str(DEFAULT_PROJECT_ROOT),
    )
)

app.add_middleware(UploadBodyLimitMiddleware)
app.add_middleware(ProcessingAdmissionMiddleware, paths=(
    {"/analyze", "/estimate", "/upload", "/slice"} if api_settings.legacy_endpoints
    else {"/analyze", "/estimate"}
) | {"/commercial/requests/email-estimate", "/commercial/requests/manufacturing-quote"})
app.add_middleware(PublicErrorMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(api_settings.cors_origins),
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "Accept", "Authorization", "Idempotency-Key",
                   "X-Quote-Measurement", "X-Quote-Campaign"],
)



@app.get("/", response_model=RootResponse)
def root():
    return {
        "name": "MyMachines 3D Quote API",
        "status": "ok",
        "version": APP_VERSION,
    }


@app.get("/health", response_model=HealthResponse)
def health():
    return {
        "status": "healthy"
    }


@app.get("/commercial/options", response_model=CommercialOptions, response_model_exclude_unset=True)
def commercial_options(response: Response):
    response.headers["Cache-Control"] = "no-store"
    return public_options(commercial_features)


async def measure(request, events, channel, campaign=None):
    operation = commercial_analytics.opted_in_operation(commercial_features, request.headers)
    if operation is not None:
        await run_in_threadpool(commercial_analytics.record, commercial_features, events,
                                f"{channel}:{operation}", campaign)


@app.post("/commercial/analytics/{event}", status_code=204, response_class=Response)
async def browser_metric(event: str, request: Request):
    if (event not in commercial_analytics.BROWSER_EVENTS
            or commercial_analytics.opted_in_operation(commercial_features, request.headers) is None):
        raise HTTPException(404, "Commercial analytics preview is not available.")
    if (request.query_params or request.headers.getlist("transfer-encoding")
            or request.headers.getlist("content-length") not in ([], ["0"])):
        raise HTTPException(400, "Invalid analytics event.")
    async for chunk in request.stream():
        if chunk:
            raise HTTPException(400, "Invalid analytics event.")
    await measure(request, (event,), "browser", campaign_from_headers(commercial_features, request.headers))
    return Response(status_code=204, headers={"Cache-Control": "no-store"})


def commercial_headers(request):
    if not preview_enabled(commercial_features):
        raise HTTPException(404, "Commercial requests are not available.")
    authorizations = request.headers.getlist("authorization")
    keys = request.headers.getlist("idempotency-key")
    if (len(authorizations) != 1 or not re.fullmatch(r"Bearer [A-Za-z0-9_-]{43}", authorizations[0])):
        raise HTTPException(403, "Estimate authorization is required.")
    if len(keys) != 1 or not re.fullmatch(r"[A-Za-z0-9_-]{16,128}", keys[0]):
        raise HTTPException(422, "A valid Idempotency-Key header is required.")
    if request.query_params:
        raise HTTPException(422, "Commercial request fields must be sent in the request body.")
    return authorizations[0][7:], keys[0]


def store_lead(request, *args, filename=None):
    operation = commercial_analytics.opted_in_operation(commercial_features, request.headers)
    campaign = campaign_from_headers(commercial_features, request.headers)
    try:
        return create_lead(*args, measure=operation is not None, campaign=campaign, filename=filename)
    except HTTPException:
        raise
    except Exception:
        unavailable()
        raise HTTPException(503, "Commercial requests are temporarily unavailable. Your estimate is still available.") from None


@app.post("/commercial/requests/email-estimate", response_model=LeadReceipt, status_code=202)
async def email_estimate_request(request: Request, response: Response):
    token, key = commercial_headers(request)
    if request.headers.get("content-type", "").split(";")[0] != "application/json":
        raise HTTPException(415, "A JSON request is required.")
    data = parse_lead(await request.body(), "email_estimate")
    response.headers["Cache-Control"] = "no-store"
    return await run_processing(request, store_lead, request, commercial_features, "email_estimate", data, token, key)


@app.post("/commercial/requests/manufacturing-quote", response_model=LeadReceipt, status_code=202)
async def manufacturing_request(request: Request, response: Response):
    token, key = commercial_headers(request)
    async with request.form(max_files=1, max_fields=1, max_part_size=16384) as form:
        if sorted(form.keys()) != ["file", "metadata"] or len(form.multi_items()) != 2:
            raise HTTPException(422, "One original STL and one metadata field are required.")
        file, metadata = form["file"], form["metadata"]
        if not hasattr(file, "read") or not isinstance(metadata, str):
            raise HTTPException(422, "Invalid manufacturing request fields.")
        data = parse_lead(metadata, "manufacturing_quote")
        filename, contents = await validate_stl_upload(file)
        response.headers["Cache-Control"] = "no-store"
        return await run_processing(
            request, store_lead, request, commercial_features, "manufacturing_quote",
            data, token, key, contents, filename=filename,
        )

def pin_configuration():
    try:
        return configuration_store.pin()
    except (OSError, sqlite3.Error, ValueError, TypeError, KeyError, RecursionError):
        raise HTTPException(503, "The server is busy. Please try again shortly.") from None


@contextmanager
def managed_inputs():
    if configuration_store is None:
        yield None
        return
    inputs = pin_configuration()
    token = current_inputs.set(inputs)
    try:
        yield inputs
    finally:
        current_inputs.reset(token)


@app.get("/options", response_model=OptionsResponse)
def get_options(response: Response):
    with managed_inputs() as inputs:
        config = load_printing_config()
    if inputs is not None:
        response.headers["Cache-Control"] = "no-store"

    materials = {}

    for material_name, material_data in config[
        "materials"
    ].items():
        materials[material_name] = {
            "label": material_data["label"],
            "qualities": material_data[
                "qualities"
            ],
        }

    qualities = {}

    for quality_name, quality_data in config[
        "qualities"
    ].items():
        qualities[quality_name] = {
            "label": quality_data["label"],
            "layer_height_mm": quality_data[
                "layer_height_mm"
            ],
        }

    machines = {}

    for machine_name, machine_data in config["machines"].items():
        machines[machine_name] = {
            "label": machine_data["label"],
            "nozzle_diameter_mm": machine_data["nozzle_diameter_mm"],
            "build_volume_mm": {
                "x": machine_data["build_volume_mm"]["x"],
                "y": machine_data["build_volume_mm"]["y"],
                "z": machine_data["build_volume_mm"]["z"],
            },
            "quoting_enabled": machine_data["quoting_enabled"],
        }

    return {
        "defaults": {
            "machine": config[
                "default_machine"
            ],
            "material": config[
                "default_material"
            ],
            "quality": config[
                "default_quality"
            ],
        },
        "materials": materials,
        "qualities": qualities,
        "machines": machines,
    }

@legacy.post("/upload", response_model=UploadResponse)
async def upload_model(request: Request, file: UploadFile = File(...)):
    filename, contents = await validate_stl_upload(file)
    return await run_processing(request, _upload_model, filename, contents, file.content_type)


def _upload_model(filename, contents, content_type):
    mesh = load_validated_stl(contents)

    return {
        "filename": filename,
        "content_type": content_type,
        "size_bytes": len(contents),
        "geometry": geometry_summary(mesh),
        "status": "analysed",
    }


@legacy.post("/slice", response_model=SliceResponse, response_model_exclude_unset=True)
async def slice_model(request: Request, file: UploadFile = File(...)):
    filename, contents = await validate_stl_upload(file)
    return await run_processing(request, _slice_model, filename, contents)


def _slice_model(filename, contents):
    with managed_inputs() as inputs:
        if inputs is None:
            return _slice_with_configuration(filename, contents)
        catalogue = load_printing_config()
        return _slice_with_configuration(filename, contents, catalogue["default_material"],
                                         catalogue["default_quality"], catalogue["default_machine"])


def _slice_with_configuration(filename, contents, material="PLA", quality="standard", machine_id="prusa_mk3s_04"):
    validate_printing_options(material, quality)
    load_validated_stl(contents)

    try:
        with workspace(PROJECT_ROOT, "uploads", directory_factory=tempfile.TemporaryDirectory) as tmp_dir:
            tmp_path = Path(tmp_dir)

            stl_path = tmp_path / "original.stl"
            stl_path.write_bytes(contents)

            result = (slice_stl(stl_path) if configuration_store is None
                      else slice_stl(stl_path, material=material, quality=quality, machine_id=machine_id))

    except (InputValidationError, SlicerTimeoutError):
        raise

    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail="Slicing failed.",
        ) from exc

    return {
        "filename": filename,
        "status": "sliced",
        "slicing": result,
    }

@app.post("/analyze", response_model=AnalyzeResponse)
async def analyze_model(
    request: Request,
    file: UploadFile = File(...),
    rotation_x: float = 0,
    rotation_y: float = 0,
    rotation_z: float = 0,
):
    """Analyze orientation and machine compatibility without slicing or pricing."""
    validate_rotations(rotation_x, rotation_y, rotation_z)
    filename, contents = await validate_stl_upload(file)
    result = await run_processing(
        request, _analyze_model, filename, contents, rotation_x, rotation_y, rotation_z
    )
    await measure(request, ("analysis_completed",), "analyze", campaign_from_headers(commercial_features, request.headers))
    return result


def _analyze_model(filename, contents, rotation_x, rotation_y, rotation_z):
    with managed_inputs():
        return _analyze_with_configuration(filename, contents, rotation_x, rotation_y, rotation_z)


def _analyze_with_configuration(filename, contents, rotation_x, rotation_y, rotation_z):
    mesh = load_validated_stl(contents)

    try:
        with workspace(PROJECT_ROOT, "analysis", directory_factory=tempfile.TemporaryDirectory) as tmp_dir:
            tmp_path = Path(tmp_dir)

            oriented_stl = tmp_path / "oriented.stl"

            # Apply the orientation selected in the viewer.
            orientation_result = orient_mesh(
                mesh=mesh,
                output_path=oriented_stl,
                x=rotation_x,
                y=rotation_y,
                z=rotation_z,
            )

            # Identify machines using the oriented dimensions.
            machine_selection = select_machine(
                orientation_result["dimensions_mm"]
            )

    except (InputValidationError, SlicerTimeoutError):
        raise

    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail="Model analysis failed.",
        ) from exc

    # The response model projects orientation onto its public allowlist.

    # Determine which machine should be shown in the viewer.
    selected_machine = machine_selection["selected_machine"]

    if selected_machine is None:
        compatible = machine_selection["compatible_machines"]

        if compatible:
            # Use the first physically compatible machine
            # when automatic quoting is not yet available.
            selected_machine = compatible[0]

        else:
            # No machine fits: display the largest configured
            # build volume as a visual reference.
            config = load_printing_config()

            largest_id, largest_data = max(
                config["machines"].items(),
                key=lambda item: (
                    item[1]["build_volume_mm"]["x"]
                    * item[1]["build_volume_mm"]["y"]
                    * item[1]["build_volume_mm"]["z"]
                ),
            )

            selected_machine = {
                "id": largest_id,
                "label": largest_data["label"],
                "build_volume_mm": largest_data["build_volume_mm"],
                "quoting_enabled": largest_data["quoting_enabled"],
            }

    return {
        "filename": filename,
        "status": machine_selection["status"],
        "orientation": orientation_result,
        "machine_selection": machine_selection,
        "display_machine": selected_machine,
    }

@app.post("/estimate", response_model=EstimateResponse, response_model_exclude_unset=True)
async def estimate_model(
    request: Request,
    response: Response,
    file: UploadFile = File(...),
    quantity: int = 1,
    material: str = "PLA",
    quality: str = "standard",
    rotation_x: float = 0,
    rotation_y: float = 0,
    rotation_z: float = 0,
):
    campaign = campaign_from_headers(commercial_features, request.headers)
    try:
        validate_quantity(quantity)
        validate_rotations(rotation_x, rotation_y, rotation_z)
        filename, contents = await validate_stl_upload(file)
        if configuration_store is not None:
            material = material if "material" in request.query_params else None
            quality = quality if "quality" in request.query_params else None
        args = (filename, contents, quantity, material, quality, rotation_x, rotation_y, rotation_z)
        if campaign:
            args += (campaign,)
        result = await run_processing(request, _estimate_model, *args)
    except Exception:
        await measure(request, ("estimate_requested", "estimate_failed"), "estimate", campaign)
        raise
    outcome = "estimate_succeeded" if result["status"] == "estimated" else "estimate_manual_review"
    await measure(request, ("estimate_requested", outcome), "estimate", campaign)
    # This response may contain a bearer token. Do not cache it at any proxy/browser.
    response.headers["Cache-Control"] = "no-store"
    return result


def _estimate_model(filename, contents, quantity, material, quality, rotation_x, rotation_y, rotation_z, campaign=None):
    inputs = None
    if configuration_store is not None:
        inputs = pin_configuration()
    elif commercial_features.lead_capture:
        try:
            inputs = EstimateInputs.capture()
        except Exception:
            unavailable()
    token = current_inputs.set(inputs)
    try:
        if material is None or quality is None:
            defaults = load_printing_config()
            material = defaults["default_material"] if material is None else material
            quality = defaults["default_quality"] if quality is None else quality
        result = _calculate_estimate(filename, contents, quantity, material, quality, rotation_x, rotation_y, rotation_z)
        if commercial_features.lead_capture and inputs is not None and result["status"] == "estimated":
            try:
                store = EstimateStore(commercial_features)
                result["commercial"] = store.save(result, contents, inputs, campaign=campaign)
            except Exception:
                unavailable()
        return result
    finally:
        current_inputs.reset(token)


def _calculate_estimate(filename, contents, quantity, material, quality, rotation_x, rotation_y, rotation_z):
    material, quality = validate_printing_options(material, quality)
    mesh = load_validated_stl(contents)
    geometry = geometry_summary(mesh)

    # ---------------------------------------------
    # Slicing
    # ---------------------------------------------

    try:
        with workspace(PROJECT_ROOT, "uploads", directory_factory=tempfile.TemporaryDirectory) as tmp_dir:
            tmp_path = Path(tmp_dir)

            # Prepare oriented STL
            oriented_stl = (
                tmp_path / "oriented.stl"
            )

            orientation_result = orient_mesh(
                mesh=mesh,
                output_path=oriented_stl,
                x=rotation_x,
                y=rotation_y,
                z=rotation_z,
            )

            # ---------------------------------------------
            # Machine selection
            # ---------------------------------------------

            machine_selection = select_machine(
                orientation_result["dimensions_mm"]
            )

            # No machine is currently eligible for
            # an automatic quotation.
            if machine_selection["status"] != "ready":
                if machine_selection["status"] == "technical_review_required":
                    message = (
                        "This model fits one or more machines, "
                        "but requires a technical review before "
                        "an automatic quote can be provided."
                    )
                else:
                    message = (
                        "The model exceeds the build volume "
                        "of all configured machines in its "
                        "current orientation."
                    )

                return {
                    "filename": filename,
                    "quantity": quantity,
                    "material": material,
                    "quality": quality,
                    "status": machine_selection["status"],
                    "message": message,
                    "geometry": geometry,
                    "orientation": orientation_result,
                    "machine_selection": machine_selection,
                    "slicing": None,
                    "pricing": None,
                }

            # ---------------------------------------------
            # Slicing
            # ---------------------------------------------

            selected_machine = machine_selection["selected_machine"]
            selected_machine_id = selected_machine["id"]

            slicing = slice_stl(
                oriented_stl,
                material=material,
                quality=quality,
                machine_id=selected_machine_id,
            )
            validate_slicing_result(slicing)

    except (InputValidationError, SlicerTimeoutError):
        raise

    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail="Slicing failed.",
        ) from exc

    # ---------------------------------------------
    # Pricing
    # ---------------------------------------------

    try:
        # Get the machine selected by the compatibility engine.
        selected_machine = machine_selection["selected_machine"]

        if selected_machine is None:
            raise ValueError(
                "No machine selected for automatic quotation."
            )

        machine_id = selected_machine["id"]

        # Load the individual costs of the selected machine.
        machine_pricing_config = load_pricing_config(
            machine_id=machine_id
        )

        # Calculate the quotation using those costs.
        pricing = calculate_pricing(
            filament_cost_eur=slicing["material_cost_eur"],
            print_time_seconds=slicing["print_time_seconds"],
            quantity=quantity,
            config=machine_pricing_config,
        )

        public_pricing = {
            "machine": pricing["machine"],
            "quantity": pricing["quantity"],
            "selling_price_eur": (
                pricing["summary"]["selling_price_eur"]
            ),
            "minimum_order_applied": (
                pricing["summary"]["minimum_order_applied"]
            ),
        }

    except (InputValidationError, SlicerTimeoutError):
        raise

    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail="Pricing failed.",
        ) from exc

    # ---------------------------------------------
    # Final result
    # ---------------------------------------------

    return {
        "filename": filename,
        "quantity": quantity,
        "material": material,
        "quality": quality,
        "status": "estimated",

        "geometry": geometry,

        "orientation": orientation_result,

        "machine_selection": machine_selection,

        "slicing": slicing,

        "pricing": public_pricing,
}


if api_settings.legacy_endpoints:
    app.include_router(legacy)
