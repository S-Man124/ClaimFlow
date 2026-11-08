
"""Combined reimbursement validation and security pipeline."""

from openpyxl import load_workbook

from app.claimflow_rules import validate_workbook, load_rows
from app.security.security_checks import check_document_security


def run_pipeline(path):
    findings = validate_workbook(path)

    workbook = load_workbook(
        path,
        read_only=True,
        data_only=True,
    )

    try:
        receipts = load_rows(workbook["Receipts"])
    finally:
        workbook.close()

    observations = []
    audit_events = []

    for receipt in receipts:
        result = check_document_security(
            claim_id=receipt["claim_id"],
            line_id=receipt["line_id"],
            document_file=receipt["document_file"],
            document_text=str(receipt.get("notes") or ""),
        )

        observations.extend(result["observations"])
        audit_events.extend(result["audit_events"])

    return {
        "findings": findings,
        "security_observations": observations,
        "audit_events": audit_events,
    }
