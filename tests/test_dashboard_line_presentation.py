"""Regression tests for dashboard financial line presentation."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest


# ============================================================
# 1. SOURCE CONFIGURATION
# ============================================================

ROOT = Path(__file__).resolve().parents[1]

JS_FILE = ROOT / "app/static/workflow_panel.js"

TEMPLATE_FILE = ROOT / "app/templates/workflow_panel.html"


# ============================================================
# 2. EXECUTE THE ACTUAL JAVASCRIPT PRESENTATION HELPER
# ============================================================

@pytest.fixture
def present_line():

    node = shutil.which("node")

    if node is None:
        pytest.skip("Node.js required for presentation tests")

    source = JS_FILE.read_text()

    start = source.index(
        "    function linePresentation("
    )

    end = source.index(
        "    function renderLines(",
        start,
    )

    helper = source[start:end]

    def execute(line, baseline_ready=True):

        # JSON encoding ensures test data is passed as data,
        # not interpolated as executable JavaScript.

        arguments = json.dumps([
            line,
            baseline_ready,
        ])

        script = (
            helper
            + "\nconst args = "
            + arguments
            + ";\n"
            + "console.log(JSON.stringify("
            + "linePresentation(...args)));"
        )

        result = subprocess.run(
            [node, "-"],
            input=script,
            capture_output=True,
            text=True,
            check=True,
            timeout=10,
        )

        return json.loads(result.stdout)

    return execute


def financial_line(
    original="amount_mismatch",
    current="amount_mismatch",
    resolved=0,
    outstanding=1,
):
    """Create synthetic public packet line fields."""

    return {
        "original_result": original,
        "current_result": current,
        "resolved_finding_count": resolved,
        "unresolved_finding_count": outstanding,
    }


# ============================================================
# 3. BASELINE READINESS
# ============================================================

@pytest.mark.parametrize(
    "baseline_ready",
    [False, None, "true", 1],
)
def test_unverified_baseline_never_appears_clean(
    present_line,
    baseline_ready,
):

    line = financial_line(
        original="No findings",
        current="No findings",
        resolved=0,
        outstanding=0,
    )

    assert present_line(line, baseline_ready) == [
        "Validation required",
        "Validation required",
        "Not verified",
        "Not verified",
    ]


# ============================================================
# 4. VERIFIED FINANCIAL FINDINGS
# ============================================================

def test_clean_verified_line(present_line):

    line = financial_line(
        original="No findings",
        current="No findings",
        resolved=0,
        outstanding=0,
    )

    assert present_line(line) == [
        "No findings",
        "No findings",
        0,
        0,
    ]


def test_open_discrepancy(present_line):

    assert present_line(financial_line()) == [
        "amount_mismatch",
        "amount_mismatch",
        0,
        1,
    ]


def test_resolved_discrepancy_preserves_history(
    present_line,
):

    line = financial_line(
        current="Resolved",
        resolved=1,
        outstanding=0,
    )

    assert present_line(line) == [
        "amount_mismatch",
        "Resolved",
        1,
        0,
    ]


def test_partial_resolution(present_line):

    line = financial_line(
        original="amount_mismatch, date_outside_period",
        current="date_outside_period",
        resolved=1,
        outstanding=1,
    )

    assert present_line(line) == [
        "amount_mismatch, date_outside_period",
        "date_outside_period",
        1,
        1,
    ]


# ============================================================
# 5. MISSING AND MALFORMED PRESENTATION FIELDS
# ============================================================

def test_missing_fields_are_not_clean_results(
    present_line,
):

    assert present_line({}) == [
        "Not verified",
        "Not verified",
        "Not verified",
        "Not verified",
    ]


@pytest.mark.parametrize(
    "invalid_count",
    [None, -1, 1.5, "0", True],
)
def test_invalid_counts_are_not_verified(
    present_line,
    invalid_count,
):

    line = financial_line(
        resolved=invalid_count,
        outstanding=invalid_count,
    )

    result = present_line(line)

    assert result[2:] == [
        "Not verified",
        "Not verified",
    ]


# ============================================================
# 6. UNTRUSTED TEXT PRESERVATION
# ============================================================

def test_untrusted_text_remains_data(present_line):

    payload = "<script>alert(1)</script>"

    line = financial_line(
        original=payload,
        current=payload,
    )

    result = present_line(line)

    # The helper must preserve text without executing it.
    # Actual DOM escaping is verified in browser acceptance.

    assert result[0] == payload
    assert result[1] == payload


# ============================================================
# 7. DASHBOARD TEMPLATE CONTRACT
# ============================================================

def test_expense_table_has_required_headings():

    template = TEMPLATE_FILE.read_text()

    headings = [
        "Line",
        "Category",
        "Claimed (USD)",
        "Original Receipt (USD)",
        "Expense Date",
        "Original Receipt Date",
        "Original Document",
        "Original Result",
        "Current Result",
        "Resolved Findings",
        "Outstanding Findings",
    ]

    for heading in headings:

        assert f"<th>{heading}</th>" in template


def test_template_preserves_human_decision_authority():

    template = TEMPLATE_FILE.read_text()

    assert "Finding resolution does not constitute final" in (
        template
    )

    assert "reviewers may approve or reject claims" in (
        template
    )
