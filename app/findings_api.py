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


from fastapi import Query  # noqa: E402
from fastapi.responses import HTMLResponse  # noqa: E402

from app.packet import build_packet, load_claims, render_html  # noqa: E402
from app.storage import list_by_claim  # noqa: E402


@router.get("/claims/{claim_id}/packet")
def claim_packet(
    claim_id: str,
    format: str = Query("html", pattern="^(html|json)$"),
):
    """Reviewer packet for one claim, built from the stored findings."""
    if not DATA_FILE.is_file():
        raise HTTPException(503, "Synthetic demo dataset is unavailable")
    claims = load_claims(DATA_FILE)
    if claim_id not in claims:
        raise HTTPException(404, "Unknown claim")
    if not list_findings():
        # An empty store would make every claim look clean.
        raise HTTPException(
            409, "Findings are not loaded. POST /api/v1/findings/load first."
        )
    packet = build_packet(
        claim_id,
        claims,
        list_findings(claim_id),
        list_by_claim("security_observations", claim_id),
        list_by_claim("audit_events", claim_id),
        list_by_claim("corrections", claim_id),
        list_by_claim("decisions", claim_id),
    )
    if format == "json":
        return packet
    return HTMLResponse(
        render_html(packet),
        headers={
            "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'"
        },
    )
