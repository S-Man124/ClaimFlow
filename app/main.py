"""ClaimFlow local development API."""

import os
import secrets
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
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates

from app.claimflow_pipeline import run_pipeline
from app.config import DATA_FILE
from app.findings_api import router as findings_router
from app.receipt_extraction import MAX_PDF_SIZE_BYTES, ReceiptExtractionError
from app.receipt_inspection import inspect_receipt
from app.receipt_worker import extract_receipt_with_timeout
from app.security.api_access import require_demo_api_key
from app.security.browser_session import (
    COOKIE_NAME,
    SESSION_LIFETIME_SECONDS,
    create_browser_session,
    create_csrf_token,
    require_browser_session,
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
    """Authenticate a local demo user."""
    expected_key = os.getenv("CLAIMFLOW_DEMO_API_KEY")

    if not expected_key:
        raise HTTPException(
            status_code=503,
            detail="Demo access is not configured",
        )

    if not secrets.compare_digest(api_key, expected_key):
        response = templates.TemplateResponse(
            request=request,
            name="login.html",
            context={"error": "Invalid development access key"},
            status_code=401,
        )
        response.headers["Cache-Control"] = "no-store"
        return response

    response = RedirectResponse(
        url="/dashboard",
        status_code=303,
    )

    response.set_cookie(
        key=COOKIE_NAME,
        value=create_browser_session(),
        max_age=SESSION_LIFETIME_SECONDS,
        httponly=True,
        secure=False,  # Local HTTP development only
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
        samesite="strict",
    )
    response.headers["Cache-Control"] = "no-store"
    return response


@app.get(
    "/dashboard",
    dependencies=[Depends(require_browser_session)],
)
def dashboard(request: Request):
    """Render the local synthetic reimbursement dashboard."""

    if not DATA_FILE.is_file():
        raise HTTPException(
            status_code=503,
            detail="Synthetic demo dataset is unavailable",
        )

    results = run_pipeline(DATA_FILE)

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
    dependencies=[Depends(require_browser_session)],
)
def inspect_receipt_from_dashboard(
    request: Request,
    claim_id: str = Form(..., min_length=1, max_length=100),
    line_id: str = Form(..., min_length=1, max_length=100),
    csrf_token: str = Form(default=""),
    file: UploadFile = File(...),
    ai_authorised: list[str] | None = Form(default=None),
):
    """Inspect a synthetic PDF with optional advisory AI processing."""

    try:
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

        results = run_pipeline(DATA_FILE)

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
    dependencies=[Depends(require_demo_api_key)],
)
def demo_results():
    """Read the local synthetic dataset for development only."""

    if not DATA_FILE.is_file():
        raise HTTPException(
            status_code=503,
            detail="Synthetic demo dataset is unavailable",
        )

    return run_pipeline(DATA_FILE)


@app.post(
    "/api/v1/receipts/inspect",
    dependencies=[Depends(require_demo_api_key)],
)
def inspect_uploaded_receipt(
    claim_id: str = Form(..., min_length=1, max_length=100),
    line_id: str = Form(..., min_length=1, max_length=100),
    file: UploadFile = File(...),
    ai_authorised: list[str] | None = Form(default=None),
):
    """Inspect a PDF receipt with optional advisory AI processing."""

    try:
        return inspect_receipt(
            claim_id=claim_id,
            line_id=line_id,
            filename=file.filename,
            file_stream=file.file,
            # Reject ambiguous or duplicate authorisation values.
            ai_authorised=(ai_authorised == ["true"]),
        )
    finally:
        file.file.close()


# Include the Firestore / Reviewer Packet endpoints
app.include_router(findings_router)