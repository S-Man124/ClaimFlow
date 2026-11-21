"""ClaimFlow local development API."""

import os
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException

from app.claimflow_pipeline import run_pipeline
from app.config import DATA_FILE
from app.findings_api import router as findings_router
from app.security.api_access import require_demo_api_key

app = FastAPI(
    title="ClaimFlow API",
    description="Reimbursement validation and security inspection",
    version="0.1.0",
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


app.include_router(findings_router)