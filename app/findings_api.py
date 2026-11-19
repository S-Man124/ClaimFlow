"""Findings endpoints backed by Firestore."""

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException

from app.claimflow_pipeline import run_pipeline
from app.security.api_access import require_demo_api_key
from app.storage import list_findings, save_results

router = APIRouter(
    prefix="/api/v1",
    dependencies=[Depends(require_demo_api_key)],
)

DATA_FILE = (
    Path(__file__).resolve().parents[1]
    / "data"
    / "ClaimFlow_Synthetic_Claims.xlsx"
)


@router.post("/findings/load")
def load_findings():
    """Run the pipeline on the synthetic dataset and store the results."""
    if not DATA_FILE.is_file():
        raise HTTPException(503, "Synthetic demo dataset is unavailable")
    return save_results(run_pipeline(DATA_FILE))


@router.get("/findings")
def get_findings(claim_id: str | None = None):
    return {"findings": list_findings(claim_id)}
