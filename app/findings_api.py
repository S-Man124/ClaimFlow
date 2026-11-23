"""Findings endpoints backed by Firestore."""

import logging

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import HTMLResponse

from app.claimflow_pipeline import run_pipeline
from app.config import DATA_FILE
from app.packet import build_packet, load_claims, render_html
from app.security.api_access import require_demo_api_key
from app.storage import list_by_claim, list_findings, save_results

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/v1",
    dependencies=[Depends(require_demo_api_key)],
)


@router.post("/findings/load")
def load_findings():
    """Run the pipeline on the synthetic dataset and store the results."""
    if not DATA_FILE.is_file():
        raise HTTPException(
            status_code=503, detail="Synthetic demo dataset is unavailable"
        )
    try:
        return save_results(run_pipeline(DATA_FILE))
    except Exception as e:
        logger.exception("ClaimFlow pipeline execution failed")
        raise HTTPException(
            status_code=500, detail="Unable to process findings"
        ) from e


@router.get("/findings")
def get_findings(claim_id: str | None = None):
    return {"findings": list_findings(claim_id)}


@router.get("/claims/{claim_id}/packet")
def claim_packet(
    claim_id: str,
    fmt: str = Query("html", pattern="^(html|json)$"),
):
    """Reviewer packet for one claim, built from the stored findings."""
    if not DATA_FILE.is_file():
        raise HTTPException(
            status_code=503, detail="Synthetic demo dataset is unavailable"
        )
    try:
        claims = load_claims(DATA_FILE)
    except Exception as e:
        logger.exception("ClaimFlow dataset loading failed")
        raise HTTPException(
            status_code=500, detail="Unable to load claim data"
        ) from e
    if claim_id not in claims:
        raise HTTPException(status_code=404, detail="Unknown claim")
    try:
        packet = build_packet(
            claim_id,
            claims,
            list_findings(claim_id),
            list_by_claim("security_observations", claim_id),
            list_by_claim("audit_events", claim_id),
            list_by_claim("corrections", claim_id),
            list_by_claim("decisions", claim_id),
        )
    except Exception as e:
        logger.exception("ClaimFlow reviewer packet generation failed")
        raise HTTPException(
            status_code=500, detail="Unable to generate reviewer packet"
        ) from e

    if fmt == "json":
        return packet
    return HTMLResponse(
        render_html(packet),
        headers={
            "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'",
            "X-Content-Type-Options": "nosniff",
        },
    )