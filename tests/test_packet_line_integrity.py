"""Regression tests for reviewer packet evidence presentation."""

from copy import deepcopy

import pytest
from openpyxl import Workbook

from app.packet import (
    build_packet,
    load_claims,
    render_html,
)


# ============================================================
# 1. SYNTHETIC TEST FIXTURES
# ============================================================

@pytest.fixture
def claims():
    """Original financial evidence must remain unchanged."""

    return {
        "C05": {
            "participant_id": "P-1005",
            "lines": [{
                "line_id": "C05-L1",
                "category": "Tuition",
                "claimed": 900.00,
                "receipt_total": 800.00,
                "expense_date": "2026-09-20",
                "receipt_date": "2026-09-20",
                "document_file": "original.pdf",
            }],
        }
    }


def finding(state="open", **overrides):
    """Construct a synthetic persisted finding."""

    return {
        "claim_id": "C05",
        "line_id": "C05-L1",
        "rule_id": "R2",
        "error_type": "amount_mismatch",
        "state": state,
        "needs_human_review": False,
        **overrides,
    }


def packet_for(claims, findings=(), corrections=()):
    """Build a packet without database access."""

    return build_packet(
        claim_id="C05",
        claims=claims,
        findings=findings,
        security=[],
        audit=[],
        corrections=corrections,
        decisions=[],
    )


# ============================================================
# 2. CLEAN AND OUTSTANDING FINDINGS
# ============================================================

def test_clean_line_has_no_findings(claims):

    packet = packet_for(claims)
    line = packet["lines"][0]

    assert line["result"] == "No findings"
    assert line["original_result"] == "No findings"
    assert line["current_result"] == "No findings"
    assert line["resolved_finding_count"] == 0
    assert line["unresolved_finding_count"] == 0
    assert packet["status"] == "ready_for_review"


@pytest.mark.parametrize(
    "state",
    ["open", "correction_submitted"],
)
def test_outstanding_finding_remains_visible(claims, state):

    packet = packet_for(claims, [finding(state)])
    line = packet["lines"][0]

    assert line["original_result"] == "amount_mismatch"
    assert line["current_result"] == "amount_mismatch"
    assert line["unresolved_finding_count"] == 1
    assert line["resolved_finding_count"] == 0
    assert packet["status"] == "needs_correction"


# ============================================================
# 3. HUMAN RESOLUTION AND HISTORICAL EVIDENCE
# ============================================================

def test_resolved_finding_preserves_original_evidence(claims):

    original_claims = deepcopy(claims)

    packet = packet_for(
        claims,
        [finding("resolved")],
    )

    line = packet["lines"][0]

    assert line["result"] == "amount_mismatch"
    assert line["original_result"] == "amount_mismatch"
    assert line["current_result"] == "Resolved"

    assert line["claimed"] == 900.00
    assert line["receipt_total"] == 800.00
    assert line["document_file"] == "original.pdf"

    assert line["resolved_finding_count"] == 1
    assert line["unresolved_finding_count"] == 0

    assert len(packet["findings"]) == 1
    assert packet["findings"][0]["state"] == "resolved"
    assert packet["unresolved_findings"] == []

    assert packet["status"] == "ready_for_review"
    assert packet["decisions"] == []

    # Packet generation must not mutate source records.
    assert claims == original_claims


def test_partial_resolution_preserves_open_discrepancy(claims):

    packet = packet_for(
        claims,
        [
            finding("resolved"),
            finding(
                "open",
                rule_id="R3",
                error_type="date_outside_period",
            ),
        ],
    )

    line = packet["lines"][0]

    assert line["original_result"] == (
        "amount_mismatch, date_outside_period"
    )

    assert line["current_result"] == "date_outside_period"
    assert line["resolved_finding_count"] == 1
    assert line["unresolved_finding_count"] == 1
    assert packet["status"] == "needs_correction"


# ============================================================
# 4. SUCCESSFUL RECHECK IS NOT HUMAN RESOLUTION
# ============================================================

def test_passing_recheck_does_not_resolve_finding(claims):

    corrections = [{
        "correction_id": "synthetic-correction",
        "claim_id": "C05",
        "line_id": "C05-L1",
        "rule_id": "R2",
        "document_file": "replacement.pdf",
        "recheck": {
            "all_rules_passed": True,
            "requires_reviewer_decision": True,
            "advisory_only": True,
        },
    }]

    packet = packet_for(
        claims,
        [finding("correction_submitted")],
        corrections,
    )

    line = packet["lines"][0]

    assert line["current_result"] == "amount_mismatch"
    assert line["unresolved_finding_count"] == 1
    assert line["receipt_total"] == 800.00

    assert packet["status"] == "needs_correction"
    assert packet["decisions"] == []
    assert packet["corrections"] == corrections


# ============================================================
# 5. UNEXPECTED STATES MUST REMAIN OUTSTANDING
# ============================================================

@pytest.mark.parametrize(
    "state",
    ["unknown", "", None],
)
def test_unexpected_state_is_not_resolved(claims, state):

    packet = packet_for(claims, [finding(state)])
    line = packet["lines"][0]

    assert line["unresolved_finding_count"] == 1
    assert line["current_result"] == "amount_mismatch"
    assert packet["status"] == "needs_correction"
    assert len(packet["unresolved_findings"]) == 1


# ============================================================
# 6. PRINTABLE HTML PRESENTATION AND ESCAPING
# ============================================================

def test_html_distinguishes_historical_results(claims):

    packet = packet_for(
        claims,
        [finding("resolved")],
    )

    html = render_html(packet)

    assert "Original receipt total (USD)" in html
    assert "Original result" in html
    assert "Current result" in html

    assert "800.00" in html
    assert "amount_mismatch" in html
    assert "Resolved" in html
    assert "No unresolved findings." in html
    assert "final claim approval" in html


def test_html_escapes_untrusted_finding_text(claims):

    packet = packet_for(
        claims,
        [
            finding(
                error_type="<script>alert(1)</script>",
                explanation="<img src=x onerror=alert(1)>",
            )
        ],
    )

    html = render_html(packet)

    assert "<script>alert(1)</script>" not in html
    assert "<img src=x onerror=alert(1)>" not in html

    assert "&lt;script&gt;" in html
    assert "&lt;img" in html


# ============================================================
# 7. COMPOSITE RECEIPT ASSOCIATIONS
# ============================================================

def test_receipts_are_associated_with_correct_claim(tmp_path):

    workbook = Workbook()

    lines = workbook.active
    lines.title = "Claim_Lines"

    lines.append([
        "claim_id",
        "participant_id",
        "line_id",
        "category",
        "claimed_amount_usd",
        "expense_date",
        "document_file",
    ])

    # Both claims deliberately reuse the same line identifier.

    lines.append([
        "C01", "P01", "L1", "Tuition",
        100, "2026-09-20", "first.pdf",
    ])

    lines.append([
        "C02", "P02", "L1", "Tuition",
        200, "2026-09-20", "second.pdf",
    ])

    receipts = workbook.create_sheet("Receipts")

    receipts.append([
        "claim_id",
        "line_id",
        "receipt_total_usd",
        "receipt_date",
    ])

    receipts.append([
        "C01", "L1", 100, "2026-09-20",
    ])

    receipts.append([
        "C02", "L1", 200, "2026-09-21",
    ])

    path = tmp_path / "composite_receipts.xlsx"

    workbook.save(path)
    workbook.close()

    loaded = load_claims(path)

    assert loaded["C01"]["lines"][0]["receipt_total"] == 100
    assert loaded["C02"]["lines"][0]["receipt_total"] == 200

    assert loaded["C01"]["lines"][0]["receipt_date"] == (
        "2026-09-20"
    )

    assert loaded["C02"]["lines"][0]["receipt_date"] == (
        "2026-09-21"
    )
