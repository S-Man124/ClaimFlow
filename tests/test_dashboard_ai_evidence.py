"""Verify safe and accurate dashboard AI evidence presentation."""

import re
from pathlib import Path

import pytest
from jinja2 import Environment, FileSystemLoader, select_autoescape


# ============================================================
# TEMPLATE CONFIGURATION
# ============================================================

TEMPLATE_DIR = (
    Path(__file__).resolve().parents[1]
    / "app"
    / "templates"
)


@pytest.fixture
def template():
    """Load the actual dashboard with HTML autoescaping enabled."""

    environment = Environment(
        loader=FileSystemLoader(TEMPLATE_DIR),
        autoescape=select_autoescape(["html", "xml"]),
    )

    return environment.get_template("dashboard.html")


@pytest.fixture
def inspection_result():
    """Create a fresh synthetic receipt inspection result."""

    return {
        "claim_id": "INT-001",
        "line_id": "INT-001-L1",
        "document_file": "synthetic_receipt.pdf",
        "page_count": 1,
        "needs_human_review": False,
        "security_observations": [],
        "audit_events": [],
        "ai_analysis": {
            "status": "success",
            "extraction": {
                "receipt_total": "250.00",
                "currency": "ZAR",
                "receipt_date": "2026-10-20",
                "amount_evidence": "Total Amount: ZAR 250.00",
                "date_evidence": "Purchase Date: 20 October 2026",
                "uncertain_fields": [],
            },
            "needs_human_review": False,
            "review_reasons": [],
            "advisory_only": True,
            "telemetry": None,
        },
    }


def render_dashboard(template, result):
    """Render the dashboard using isolated synthetic data."""

    return template.render(
        findings=[],
        security_observations=[],
        audit_events=[],
        csrf_token="synthetic-csrf-token",
        inspection_result=result,
        inspection_error=None,
    )


def normalise_whitespace(content):
    """Allow assertions across multiline HTML formatting."""

    return re.sub(r"\s+", " ", content).strip()


# ============================================================
# INTERNATIONAL CURRENCY PRESENTATION
# ============================================================


@pytest.mark.parametrize(
    "currency, amount",
    [
        ("ZAR", "250.00"),
        ("USD", "75.50"),
        ("GBP", "120.50"),
        ("JPY", "4500"),
        ("KWD", "12.375"),
    ],
)
def test_original_currency_and_precision_preserved(
    template,
    inspection_result,
    currency,
    amount,
):
    """Never round or convert original receipt denominations."""

    evidence = inspection_result["ai_analysis"]["extraction"]

    evidence["currency"] = currency
    evidence["receipt_total"] = amount
    evidence["amount_evidence"] = (
        f"Total Amount: {currency} {amount}"
    )

    rendered = normalise_whitespace(
        render_dashboard(template, inspection_result)
    )

    assert "Verified receipt evidence" in rendered

    assert re.search(
        rf"<strong>\s*{re.escape(amount)}\s*</strong>",
        rendered,
    )

    assert re.search(
        rf"<strong>\s*{currency}\s*</strong>",
        rendered,
    )

    assert f"Total Amount: {currency} {amount}" in rendered
    assert "2026-10-20" in rendered
    assert "No currency conversion performed." in rendered


# ============================================================
# AI PROCESSING STATUS PRESENTATION
# ============================================================


@pytest.mark.parametrize(
    "status, expected_label",
    [
        ("success", "Verified receipt evidence"),
        ("needs_review", "Unverified evidence — Review required"),
        ("disabled", "AI processing disabled"),
        ("not_authorised", "Local inspection only"),
        ("unavailable", "AI service unavailable"),
        ("invalid_input", "Invalid extraction input"),
        (
            "invalid_model_output",
            "AI response could not be validated",
        ),
        (
            "unexpected_status",
            "Unrecognised result — Review required",
        ),
    ],
)
def test_ai_processing_status(
    template,
    inspection_result,
    status,
    expected_label,
):
    """Display the correct status without overstating success."""

    ai = inspection_result["ai_analysis"]

    ai["status"] = status

    needs_review = status not in {
        "success",
        "disabled",
        "not_authorised",
    }

    ai["needs_human_review"] = needs_review
    inspection_result["needs_human_review"] = needs_review

    if status not in {"success", "needs_review"}:
        ai["extraction"] = None

    rendered = normalise_whitespace(
        render_dashboard(template, inspection_result)
    )

    assert expected_label in rendered

    if status != "success":
        assert "Verified receipt evidence" not in rendered

    if needs_review:
        assert "Additional AI review required" in rendered


# ============================================================
# UNCERTAIN AND MISSING EVIDENCE
# ============================================================


def test_unverified_candidates_are_clearly_identified(
    template,
    inspection_result,
):
    """Uncertain evidence must never receive a verified label."""

    ai = inspection_result["ai_analysis"]

    ai["status"] = "needs_review"
    ai["needs_human_review"] = True
    ai["review_reasons"] = [
        "unverified_amount_or_currency",
    ]

    ai["extraction"]["uncertain_fields"] = ["currency"]

    inspection_result["needs_human_review"] = True

    rendered = normalise_whitespace(
        render_dashboard(template, inspection_result)
    )

    assert "Unverified evidence — Review required" in rendered
    assert "unverified extraction candidates" in rendered
    assert "Uncertain fields" in rendered
    assert "unverified amount or currency" in rendered
    assert "Verified receipt evidence" not in rendered


def test_missing_evidence_does_not_invent_currency(
    template,
    inspection_result,
):
    """Missing values must remain unverified."""

    ai = inspection_result["ai_analysis"]

    ai["status"] = "needs_review"
    ai["needs_human_review"] = True

    ai["extraction"].update({
        "receipt_total": "",
        "currency": "",
        "receipt_date": "",
        "amount_evidence": "",
        "date_evidence": "",
    })

    inspection_result["needs_human_review"] = True

    rendered = render_dashboard(template, inspection_result)

    assert rendered.count("Not verified") == 3
    assert "Supporting amount evidence" not in rendered
    assert "Supporting date evidence" not in rendered
    assert "Verified receipt evidence" not in rendered


# ============================================================
# HTML INJECTION PROTECTION
# ============================================================


def test_untrusted_ai_content_is_html_escaped(
    template,
    inspection_result,
):
    """AI-generated content must render as text, not HTML."""

    payload = '<script>alert("claimflow-test")</script>'

    ai = inspection_result["ai_analysis"]

    ai["status"] = "needs_review"
    ai["needs_human_review"] = True
    ai["review_reasons"] = [payload]

    ai["extraction"].update({
        "receipt_total": payload,
        "currency": payload,
        "receipt_date": payload,
        "amount_evidence": payload,
        "date_evidence": payload,
        "uncertain_fields": [payload],
    })

    inspection_result["needs_human_review"] = True

    rendered = render_dashboard(template, inspection_result)

    assert payload not in rendered
    assert "<script>" not in rendered
    assert rendered.count("&lt;script&gt;") == 7
    assert rendered.count("&lt;/script&gt;") == 7


# ============================================================
# SECURITY AND HUMAN DECISION AUTHORITY
# ============================================================


def test_verified_ai_cannot_hide_local_security_warning(
    template,
    inspection_result,
):
    """Verified financial evidence does not clear security flags."""

    inspection_result["needs_human_review"] = True

    inspection_result["security_observations"] = [
        {
            "rule_id": "R7",
            "message": "Suspicious document instructions detected.",
            "needs_human_review": True,
        },
    ]

    rendered = normalise_whitespace(
        render_dashboard(template, inspection_result)
    )

    assert "Verified receipt evidence" in rendered
    assert "Yes — Review required" in rendered
    assert "Suspicious document instructions detected." in rendered
    assert "No additional inspection flags" not in rendered


def test_human_decision_authority_is_preserved(
    template,
    inspection_result,
):
    """Successful AI extraction never constitutes claim approval."""

    rendered = normalise_whitespace(
        render_dashboard(template, inspection_result)
    )

    assert "Human decision authority" in rendered
    assert "AI evidence is advisory only." in rendered
    assert "Final decisions require an authorised human reviewer." in rendered
    assert "No additional inspection flags" in rendered


# ============================================================
# AI RELIABILITY TELEMETRY
# ============================================================


@pytest.fixture
def reliability_telemetry():
    """Synthetic telemetry representing successful retry recovery."""

    return {
        "primary_model": "gemini-3.5-flash-lite",
        "successful_model": "gemini-3.5-flash-lite",
        "outcome": "success",
        "attempt_count": 2,
        "retry_count": 1,
        "failed_attempts": 1,
        "failover_used": False,
        "recovered": True,
        "total_latency_seconds": 3.81,
        "attempts": [
            {
                "attempt": 1,
                "model": "gemini-3.5-flash-lite",
                "outcome": "failed",
                "http_status": 503,
                "latency_seconds": 0.81,
            },
            {
                "attempt": 2,
                "model": "gemini-3.5-flash-lite",
                "outcome": "success",
                "http_status": None,
                "latency_seconds": 2.00,
            },
        ],
    }


@pytest.mark.parametrize(
    "outcome, recovered, expected_label",
    [
        (
            "success",
            True,
            "Recovered from a temporary provider failure",
        ),
        (
            "success",
            False,
            "Provider response received",
        ),
        (
            "not_attempted",
            False,
            "No provider attempt recorded",
        ),
        (
            "budget_exhausted",
            False,
            "Processing budget exhausted",
        ),
        (
            "unavailable",
            False,
            "Provider unavailable",
        ),
        (
            "unexpected_outcome",
            False,
            "Provider outcome not confirmed",
        ),
    ],
)
def test_reliability_outcome_presentation(
    template,
    inspection_result,
    reliability_telemetry,
    outcome,
    recovered,
    expected_label,
):
    """Present recorded provider outcomes accurately."""

    reliability_telemetry.update({
        "outcome": outcome,
        "recovered": recovered,
    })

    if outcome != "success":
        reliability_telemetry["successful_model"] = None

        inspection_result["ai_analysis"].update({
            "status": "unavailable",
            "needs_human_review": True,
            "extraction": None,
        })

        inspection_result["needs_human_review"] = True

    inspection_result["ai_analysis"]["telemetry"] = (
        reliability_telemetry
    )

    rendered = normalise_whitespace(
        render_dashboard(template, inspection_result)
    )

    assert "AI Processing Reliability" in rendered
    assert expected_label in rendered


def test_recovery_metrics_and_attempt_history(
    template,
    inspection_result,
    reliability_telemetry,
):
    """Display recorded retry metrics and HTTP failure history."""

    inspection_result["ai_analysis"]["telemetry"] = (
        reliability_telemetry
    )

    rendered = normalise_whitespace(
        render_dashboard(template, inspection_result)
    )

    assert re.search(
        r"Attempts</span>\s*<strong>\s*2\s*</strong>",
        rendered,
    )

    assert re.search(
        r"Retries</span>\s*<strong>\s*1\s*</strong>",
        rendered,
    )

    assert "3.81s" in rendered
    assert "Attempt History" in rendered
    assert re.search(r"<td>\s*503\s*</td>", rendered)
    assert "0.81s" in rendered
    assert "2.00s" in rendered
    assert "gemini-3.5-flash-lite" in rendered


def test_alternative_model_failover_presentation(
    template,
    inspection_result,
    reliability_telemetry,
):
    """Display simulated alternative-model recovery accurately."""

    reliability_telemetry.update({
        "successful_model": "gemini-3.1-flash-lite",
        "failover_used": True,
    })

    reliability_telemetry["attempts"][-1]["model"] = (
        "gemini-3.1-flash-lite"
    )

    inspection_result["ai_analysis"]["telemetry"] = (
        reliability_telemetry
    )

    rendered = normalise_whitespace(
        render_dashboard(template, inspection_result)
    )

    assert (
        "Successful model:</strong> gemini-3.1-flash-lite"
        in rendered
    )

    assert "Alternative model used:</strong> Yes" in rendered


def test_missing_telemetry_hides_reliability_panel(
    template,
    inspection_result,
):
    """Do not invent performance metrics for local inspection."""

    inspection_result["ai_analysis"].update({
        "status": "not_authorised",
        "extraction": None,
        "telemetry": None,
    })

    rendered = render_dashboard(template, inspection_result)

    assert "Local inspection only" in rendered
    assert "AI Processing Reliability" not in rendered
    assert "Attempt History" not in rendered


def test_missing_metrics_are_not_invented(
    template,
    inspection_result,
):
    """Distinguish missing measurements from recorded zeroes."""

    inspection_result["ai_analysis"]["telemetry"] = {
        "outcome": "unavailable",
    }

    rendered = normalise_whitespace(
        render_dashboard(template, inspection_result)
    )

    assert "AI Processing Reliability" in rendered

    for label in ("Attempts", "Retries", "Processing time"):
        assert re.search(
            rf"{label}</span>\s*<strong>"
            r"\s*Not recorded\s*</strong>",
            rendered,
        )

    assert "Attempt History" not in rendered


def test_recorded_zero_metrics_are_preserved(
    template,
    inspection_result,
):
    """A measured zero must not be treated as missing data."""

    inspection_result["ai_analysis"]["telemetry"] = {
        "outcome": "not_attempted",
        "attempt_count": 0,
        "retry_count": 0,
        "total_latency_seconds": 0.0,
        "attempts": [],
        "recovered": False,
        "failover_used": False,
    }

    rendered = normalise_whitespace(
        render_dashboard(template, inspection_result)
    )

    for label in ("Attempts", "Retries"):
        assert re.search(
            rf"{label}</span>\s*<strong>\s*0\s*</strong>",
            rendered,
        )

    assert "0.00s" in rendered
    assert "No provider attempt recorded" in rendered


def test_telemetry_content_is_html_escaped(
    template,
    inspection_result,
    reliability_telemetry,
):
    """Operational metadata must not execute injected HTML."""

    payload = '<script>alert("telemetry-test")</script>'

    reliability_telemetry["primary_model"] = payload
    reliability_telemetry["successful_model"] = payload
    reliability_telemetry["attempts"][0]["model"] = payload
    reliability_telemetry["attempts"][0]["outcome"] = payload

    inspection_result["ai_analysis"]["telemetry"] = (
        reliability_telemetry
    )

    rendered = render_dashboard(template, inspection_result)

    assert payload not in rendered
    assert "<script>" not in rendered
    assert rendered.count("&lt;script&gt;") == 4


def test_provider_success_does_not_verify_evidence(
    template,
    inspection_result,
    reliability_telemetry,
):
    """Transport recovery cannot override evidence uncertainty."""

    inspection_result["ai_analysis"].update({
        "status": "needs_review",
        "needs_human_review": True,
        "review_reasons": ["unverified_amount_or_currency"],
        "telemetry": reliability_telemetry,
    })

    inspection_result["needs_human_review"] = True

    rendered = normalise_whitespace(
        render_dashboard(template, inspection_result)
    )

    assert "Recovered from a temporary provider failure" in rendered
    assert "Unverified evidence — Review required" in rendered
    assert "Yes — Review required" in rendered
    assert "Verified receipt evidence" not in rendered


# ============================================================
# BROWSER FORM STRUCTURE AND SECURITY
# ============================================================


from html.parser import HTMLParser


class DashboardFormParser(HTMLParser):
    """Collect input controls belonging to each HTML form."""

    def __init__(self):
        super().__init__()
        self.forms = {}
        self.current_form = None

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)

        if tag == "form":
            self.current_form = attributes.get("action")

            if self.current_form:
                self.forms[self.current_form] = []

        elif tag == "input" and self.current_form:
            self.forms[self.current_form].append(attributes)

    def handle_endtag(self, tag):
        if tag == "form":
            self.current_form = None


def parse_dashboard_forms(content):
    """Inspect actual form ownership rather than text position."""

    parser = DashboardFormParser()
    parser.feed(content)

    return parser.forms


def test_ai_authorisation_is_unchecked_by_default(
    template,
    inspection_result,
):
    """Require deliberate opt-in without duplicate form values."""

    rendered = render_dashboard(template, inspection_result)

    forms = parse_dashboard_forms(rendered)

    controls = forms["/dashboard/receipts/inspect"]

    authorisation = [
        control
        for control in controls
        if control.get("name") == "ai_authorised"
    ]

    assert len(authorisation) == 1

    checkbox = authorisation[0]

    assert checkbox["type"] == "checkbox"
    assert checkbox["value"] == "true"
    assert "checked" not in checkbox
    assert "required" not in checkbox

    assert "Google Gemini" in rendered
    assert "synthetic demonstration document" in rendered


@pytest.mark.parametrize(
    "action",
    [
        "/logout",
        "/dashboard/receipts/inspect",
    ],
)
def test_csrf_token_belongs_to_correct_form(
    template,
    inspection_result,
    action,
):
    """Each protected form must contain its own CSRF input."""

    rendered = render_dashboard(template, inspection_result)

    forms = parse_dashboard_forms(rendered)

    tokens = [
        control
        for control in forms[action]
        if control.get("name") == "csrf_token"
    ]

    assert len(tokens) == 1
    assert tokens[0]["type"] == "hidden"
    assert tokens[0]["value"] == "synthetic-csrf-token"


def test_logout_using_rendered_form_token(monkeypatch):
    """Submit the actual rendered logout form to the endpoint."""

    from fastapi.testclient import TestClient
    from app.main import app

    api_key = "synthetic-dashboard-test-key"

    from browser_auth_support import (
        BROWSER_TOKEN,
        browser_auth_environment,
    )

    # Configure the individual reviewer identity and session.
    for name, value in browser_auth_environment().items():
        monkeypatch.setenv(name, value)

    api_key = BROWSER_TOKEN

    with TestClient(app) as client:

        login = client.post(
            "/login",
            data={"api_key": api_key},
            follow_redirects=False,
        )

        assert login.status_code == 303

        dashboard = client.get("/dashboard")

        assert dashboard.status_code == 200

        forms = parse_dashboard_forms(dashboard.text)

        # Submit the hidden controls from the actual logout form.
        form_data = {
            control["name"]: control.get("value", "")
            for control in forms["/logout"]
            if control.get("type") == "hidden"
            and control.get("name")
        }

        assert form_data.get("csrf_token")

        logout = client.post(
            "/logout",
            data=form_data,
            follow_redirects=False,
        )

        assert logout.status_code == 303

        # Verify that the previous session no longer grants access.
        protected = client.get(
            "/dashboard",
            follow_redirects=False,
        )

        assert protected.status_code == 401
