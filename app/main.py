
"""ClaimFlow local development API."""

from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException

from app.claimflow_pipeline import run_pipeline

from app.security.api_access import require_demo_api_key


app = FastAPI(
    title="ClaimFlow API",
    description="Reimbursement validation and security inspection",
    version="0.1.0",
)

DATA_FILE = (
    Path(__file__).resolve().parents[1]
    / "data"
    / "ClaimFlow_Synthetic_Claims.xlsx"
)


@app.get("/health")
def health():
    return {
        "status": "healthy",
        "service": "ClaimFlow",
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


from app.findings_api import router as findings_router  # noqa: E402

app.include_router(findings_router)
