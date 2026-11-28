"""ClaimFlow local development API."""

import os
import tempfile
from pathlib import Path

from fastapi import (
    Depends,
    FastAPI,
    File,
    Form,
    HTTPException,
    Request,
    UploadFile,
)
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from app.claimflow_pipeline import run_pipeline
from app.config import DATA_FILE
from app.findings_api import router as findings_router
from app.receipt_extraction import MAX_PDF_SIZE_BYTES, ReceiptExtractionError
from app.receipt_inspection import inspect_receipt
from app.receipt_worker import extract_receipt_with_timeout
from app.security.api_identity import require_reviewer_api_identity
from app.security.credentials import (
    CredentialConfigurationError,
    authenticate_access_token,
)
from app.security.permissions import Action, Role
from app.security.identity import AuthenticatedIdentity
from app.security.access_control import (
    require_action_access,
    require_dataset_access,
)
from app.security.browser_session import (
    COOKIE_NAME,
    SESSION_LIFETIME_SECONDS,
    create_browser_session,
    create_csrf_token,
    require_reviewer_session,
    secure_cookie_enabled,
    verify_csrf_token,
)
from app.security.security_checks import check_document_security

app = FastAPI(
    title="ClaimFlow API",
    description="Reimbursement validation and security inspection",
    version="0.1.0",
)

templates = Jinja2Templates(
    directory=str(Path(__file__).resolve().parent / "templates")
)


def reviewer_safe_results(results: dict) -> dict:
    """Remove raw audit records from reviewer-facing results.

    Preserve security observations and an aggregate event
    count without exposing actor identities or audit details.
    """

    safe_results = dict(results)

    audit_events = safe_results.pop("audit_events", [])

    safe_results["audit_event_count"] = len(audit_events)
    safe_results["audit_visible"] = False

    return safe_results


@app.get("/health")
def health():
    from app.storage import get_db

    db_ok = True
    try:
        next(get_db().collection("_health").limit(1).stream(), None)
    except Exception:
        db_ok = False
    return {
        "status": "healthy" if db_ok else "degraded",
        "service": "ClaimFlow",
        "firestore": "ok" if db_ok else "unreachable",
        "emulator": os.getenv("FIRESTORE_EMULATOR_HOST") or None,
    }


@app.get("/login")
def login_page(request: Request):
    """Display the local development login page."""
    response = templates.TemplateResponse(
        request=request,
        name="login.html",
        context={"error": None},
    )
    response.headers["Cache-Control"] = "no-store"
    return response


@app.post("/login")
def login(
    request: Request,
    api_key: str = Form(...),
):
    """Authenticate an individual ClaimFlow user."""

    try:
        identity = authenticate_access_token(api_key)

    except CredentialConfigurationError:
        raise HTTPException(
            status_code=503,
            detail="Authentication service unavailable",
        ) from None

    if identity is None:
        response = templates.TemplateResponse(
            request=request,
            name="login.html",
            context={"error": "Invalid access credential"},
            status_code=401,
        )
        response.headers["Cache-Control"] = "no-store"
        return response

    # Do not expose the full reviewer dataset to other roles.
    # Their dedicated views will be implemented separately.
    if identity.role is not Role.REVIEWER:
        raise HTTPException(
            status_code=403,
            detail="Reviewer access required",
        )

    response = RedirectResponse(
        url="/dashboard",
        status_code=303,
    )

    response.set_cookie(
        key=COOKIE_NAME,
        value=create_browser_session(identity),
        max_age=SESSION_LIFETIME_SECONDS,
        httponly=True,
        secure=secure_cookie_enabled(),
        samesite="strict",
        path="/",
    )
    response.headers["Cache-Control"] = "no-store"
    return response


@app.post("/logout")
def logout(
    request: Request,
    csrf_token: str = Form(default=""),
):
    """Clear the local browser session after CSRF verification."""

    verify_csrf_token(request, csrf_token)

    response = RedirectResponse(
        url="/login",
        status_code=303,
    )
    response.delete_cookie(
        key=COOKIE_NAME,
        path="/",
        httponly=True,
        secure=secure_cookie_enabled(),
        samesite="strict",
    )
    response.headers["Cache-Control"] = "no-store"
    return response


@app.get(
    "/dashboard",
    dependencies=[Depends(require_reviewer_session)],
)
def dashboard(
    request: Request,
    identity: AuthenticatedIdentity = Depends(
        require_reviewer_session
    ),
):
    """Render the local synthetic reimbursement dashboard."""

    require_dataset_access(identity, Action.VIEW)

    if not DATA_FILE.is_file():
        raise HTTPException(
            status_code=503,
            detail="Synthetic demo dataset is unavailable",
        )

    results = reviewer_safe_results(run_pipeline(DATA_FILE))

    response = templates.TemplateResponse(
        request=request,
        name="dashboard.html",
        context={
            **results,
            "csrf_token": create_csrf_token(request),
        },
    )
    response.headers["Cache-Control"] = "no-store"
    return response


@app.post(
    "/dashboard/receipts/inspect",
    dependencies=[Depends(require_reviewer_session)],
)
def inspect_receipt_from_dashboard(
    request: Request,
    identity: AuthenticatedIdentity = Depends(
        require_reviewer_session
    ),
    claim_id: str = Form(..., min_length=1, max_length=100),
    line_id: str = Form(..., min_length=1, max_length=100),
    csrf_token: str = Form(default=""),
    file: UploadFile = File(...),
    ai_authorised: list[str] | None = Form(default=None),
):
    """Inspect a synthetic PDF with optional advisory AI processing."""

    try:
        # Validate the authenticated role before processing.
        require_action_access(identity, Action.INSPECT)
        require_dataset_access(identity, Action.VIEW)

        # Reject cross-site form submissions.
        verify_csrf_token(request, csrf_token)

        # Reuse the same inspection engine as the API.
        try:
            inspection_result = inspect_receipt(
                claim_id=claim_id,
                line_id=line_id,
                filename=file.filename,
                file_stream=file.file,
                # Require exactly one explicit opt-in value.
                ai_authorised=(ai_authorised == ["true"]),
            )
            # Do not expose raw inspection audit records.
            inspection_result = reviewer_safe_results(
                inspection_result
            )

            inspection_error = None

        except HTTPException as exc:
            inspection_result = None
            inspection_error = exc.detail

        # Reload the existing synthetic dashboard findings.
        if not DATA_FILE.is_file():
            raise HTTPException(
                status_code=503,
                detail="Synthetic demo dataset is unavailable",
            )

        results = reviewer_safe_results(run_pipeline(DATA_FILE))

        response = templates.TemplateResponse(
            request=request,
            name="dashboard.html",
            context={
                **results,
                "csrf_token": create_csrf_token(request),
                "inspection_result": inspection_result,
                "inspection_error": inspection_error,
            },
        )
        response.headers["Cache-Control"] = "no-store"
        return response

    finally:
        file.file.close()


@app.get(
    "/api/v1/demo/results",
    dependencies=[Depends(require_reviewer_api_identity)],
)
def demo_results(
    identity: AuthenticatedIdentity = Depends(
        require_reviewer_api_identity
    ),
):
    """Read the local synthetic dataset for development only."""

    require_dataset_access(identity, Action.VIEW)

    if not DATA_FILE.is_file():
        raise HTTPException(
            status_code=503,
            detail="Synthetic demo dataset is unavailable",
        )

    results = reviewer_safe_results(
        run_pipeline(DATA_FILE)
    )

    return JSONResponse(
        content=jsonable_encoder(results),
        headers={
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@app.post(
    "/api/v1/receipts/inspect",
    dependencies=[Depends(require_reviewer_api_identity)],
)
def inspect_uploaded_receipt(
    identity: AuthenticatedIdentity = Depends(
        require_reviewer_api_identity
    ),
    claim_id: str = Form(..., min_length=1, max_length=100),
    line_id: str = Form(..., min_length=1, max_length=100),
    file: UploadFile = File(...),
    ai_authorised: list[str] | None = Form(default=None),
):
    """Inspect a PDF receipt with optional advisory AI processing."""

    try:
        # Inspection is an operational reviewer permission.
        require_action_access(identity, Action.INSPECT)

        # Standalone inspection does not modify stored claims.
        # Preserve international synthetic receipt testing.
        result = inspect_receipt(
            claim_id=claim_id,
            line_id=line_id,
            filename=file.filename,
            file_stream=file.file,
            # Reject ambiguous or duplicate authorisation values.
            ai_authorised=(ai_authorised == ["true"]),
        )

        return JSONResponse(
            content=jsonable_encoder(
                reviewer_safe_results(result)
            ),
            headers={
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
            },
        )

    finally:
        file.file.close()


# Include the Firestore / Reviewer Packet endpoints
app.include_router(findings_router)


# ============================================================
# AUTHENTICATED BROWSER WORKFLOW
# ============================================================

from app.browser_workflow import router as browser_workflow_router

app.include_router(browser_workflow_router)


# ============================================================
# CLAIMFLOW STATIC FRONTEND ASSETS
# ============================================================

from pathlib import Path as StaticAssetPath
from fastapi.staticfiles import StaticFiles

app.mount(
    "/static",
    StaticFiles(
        directory=(
            StaticAssetPath(__file__).resolve().parent
            / "static"
        )
    ),
    name="static",
)
