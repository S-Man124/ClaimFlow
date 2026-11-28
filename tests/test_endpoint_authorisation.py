"""Permanent HTTP regression tests for ClaimFlow access control.

These tests exercise the actual FastAPI application while
isolating storage and external business operations.

All credentials and participant records are synthetic.
"""

import json
from datetime import datetime, timezone
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.security.credentials import digest_access_token


# ============================================================
# 1. SYNTHETIC IDENTITIES
# ============================================================

TOKENS = {
    "submitter": "a" * 64,
    "reviewer": "b" * 64,
    "admin": "c" * 64,
    "second_submitter": "d" * 64,
}

LEGACY_TOKEN = "f" * 64


def headers(role):
    """Return an individual credential for the requested identity."""

    if role is None:
        return {}

    if role == "legacy":
        return {"X-API-Key": LEGACY_TOKEN}

    return {"X-API-Key": TOKENS[role]}


@pytest.fixture
def client(monkeypatch):
    """Configure isolated identities and disable external AI."""

    registry = [
        {
            "actor_id": "participant-one",
            "role": "submitter",
            "participant_id": "P-1001",
            "token_digest": digest_access_token(
                TOKENS["submitter"]
            ),
        },
        {
            "actor_id": "reviewer-one",
            "role": "reviewer",
            "token_digest": digest_access_token(
                TOKENS["reviewer"]
            ),
        },
        {
            "actor_id": "administrator-one",
            "role": "admin",
            "token_digest": digest_access_token(
                TOKENS["admin"]
            ),
        },
        {
            "actor_id": "participant-two",
            "role": "submitter",
            "participant_id": "P-1002",
            "token_digest": digest_access_token(
                TOKENS["second_submitter"]
            ),
        },
    ]

    monkeypatch.setenv(
        "CLAIMFLOW_IDENTITIES_JSON",
        json.dumps(registry),
    )

    monkeypatch.setenv(
        "CLAIMFLOW_DEMO_API_KEY",
        LEGACY_TOKEN,
    )

    monkeypatch.setenv(
        "CLAIMFLOW_SESSION_SECRET",
        "e" * 64,
    )

    monkeypatch.setenv(
        "CLAIMFLOW_ALLOW_LOCAL_HTTP",
        "true",
    )

    monkeypatch.setenv(
        "CLAIMFLOW_AI_RECEIPT_ENABLED",
        "false",
    )

    with TestClient(app) as test_client:
        yield test_client


# ============================================================
# 2. FINDINGS ACCESS CONTROL
# ============================================================

@pytest.mark.parametrize(
    "role, query, expected",
    [
        (None, "", 401),
        ("legacy", "", 401),
        ("submitter", "", 403),
        ("submitter", "?claim_id=C01", 200),
        ("submitter", "?claim_id=C02", 404),
        ("submitter", "?claim_id=", 404),
        ("submitter", "?claim_id=UNKNOWN", 404),
        ("second_submitter", "?claim_id=C02", 200),
        ("second_submitter", "?claim_id=C01", 404),
        ("reviewer", "", 200),
        ("reviewer", "?claim_id=C01", 200),
        ("admin", "", 200),
        ("admin", "?claim_id=C01", 200),
        ("admin", "?claim_id=", 404),
    ],
)
def test_findings_access(client, role, query, expected):
    """Reject unauthorised access before querying stored findings."""

    with patch(
        "app.findings_api.list_findings",
        return_value=[],
    ) as storage:

        response = client.get(
            "/api/v1/findings" + query,
            headers=headers(role),
        )

        assert response.status_code == expected

        if expected == 200:
            storage.assert_called_once()

            assert (
                response.headers["cache-control"]
                == "no-store"
            )
        else:
            storage.assert_not_called()


def test_findings_filter_cross_participant_records(client):
    """Defensively reject incorrectly scoped storage records."""

    records = [
        {
            "claim_id": "C01",
            "line_id": "C01-L1",
            "rule_id": "R2",
        },
        {
            "claim_id": "C02",
            "line_id": "C02-L1",
            "rule_id": "R2",
        },
        {
            "claim_id": "C01",
            "line_id": "C02-L1",
            "rule_id": "R2",
        },
    ]

    with patch(
        "app.findings_api.list_findings",
        return_value=records,
    ):

        response = client.get(
            "/api/v1/findings?claim_id=C01",
            headers=headers("submitter"),
        )

    assert response.status_code == 200

    assert response.json()["findings"] == [records[0]]


# ============================================================
# 3. FINDINGS LOAD PERMISSIONS
# ============================================================

@pytest.mark.parametrize(
    "role, expected",
    [
        (None, 401),
        ("legacy", 401),
        ("submitter", 403),
        ("admin", 403),
        ("reviewer", 200),
    ],
)
def test_findings_load_permissions(client, role, expected):
    """Only reviewers may execute the findings loading operation."""

    with patch(
        "app.findings_api.persist_dataset_baselines",
        return_value={
            "findings": 0,
            "security_observations": 0,
            "audit_events": 0,
        },
    ) as storage:

        response = client.post(
            "/api/v1/findings/load",
            headers=headers(role),
        )

        assert response.status_code == expected

        if expected == 200:
            storage.assert_called_once()
        else:
            storage.assert_not_called()


# ============================================================
# 4. CLAIM PACKET OWNERSHIP AND AUDIT CONFIDENTIALITY
# ============================================================

@pytest.mark.parametrize(
    "role, claim_id, expected",
    [
        (None, "C01", 401),
        ("legacy", "C01", 401),
        ("submitter", "C01", 200),
        ("submitter", "C02", 404),
        ("submitter", "UNKNOWN", 404),
        ("second_submitter", "C02", 200),
        ("second_submitter", "C01", 404),
        ("reviewer", "C01", 200),
        ("admin", "C01", 200),
    ],
)
def test_packet_access(client, role, claim_id, expected):
    """Enforce trusted claim ownership before reading storage."""

    with (
        patch(
            "app.packet_readiness.read_packet_workflow",
            return_value=(None, None),
        ),
        patch(
            "app.findings_api.list_findings",
            return_value=[],
        ) as findings,
        patch(
            "app.findings_api.list_by_claim",
            return_value=[],
        ) as storage,
    ):

        response = client.get(
            f"/api/v1/claims/{claim_id}/packet?fmt=json",
            headers=headers(role),
        )

        assert response.status_code == expected

        if expected == 200:
            findings.assert_called_once()

            assert response.json()["claim_id"] == claim_id
        else:
            findings.assert_not_called()
            storage.assert_not_called()


@pytest.mark.parametrize(
    "role",
    ["submitter", "reviewer", "admin"],
)
@pytest.mark.parametrize("fmt", ["json", "html"])
def test_packet_audit_confidentiality(client, role, fmt):
    """Only administrators may retrieve raw packet audit records."""

    timestamp = datetime(
        2026, 11, 28,
        tzinfo=timezone.utc,
    )

    audit_event = {
        "claim_id": "C01",
        "actor_id": "private-audit-actor",
        "event_type": "CLAIM_REVIEWED",
        "timestamp": timestamp,
        "details": {
            "message": "private-audit-marker",
        },
    }

    def stored_records(collection, claim_id):
        if collection == "audit_events":
            return [audit_event]

        return []

    with (
        patch(
            "app.packet_readiness.read_packet_workflow",
            return_value=(None, None),
        ),
        patch(
            "app.findings_api.list_findings",
            return_value=[],
        ),
        patch(
            "app.findings_api.list_by_claim",
            side_effect=stored_records,
        ) as storage,
    ):

        response = client.get(
            f"/api/v1/claims/C01/packet?fmt={fmt}",
            headers=headers(role),
        )

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"

    audit_queries = [
        call
        for call in storage.call_args_list
        if call.args
        and call.args[0] == "audit_events"
    ]

    if role == "admin":

        assert len(audit_queries) == 1
        assert "private-audit-actor" in response.text

        if fmt == "json":
            payload = response.json()

            assert payload["audit_visible"] is True

            assert (
                payload["audit_events"][0]["timestamp"]
                == timestamp.isoformat()
            )

    else:

        assert not audit_queries
        assert "private-audit-actor" not in response.text
        assert "private-audit-marker" not in response.text

        if fmt == "json":
            payload = response.json()

            assert payload["audit_visible"] is False
            assert "audit_events" not in payload


# ============================================================
# 5. REVIEWER DEMONSTRATION API
# ============================================================

@pytest.mark.parametrize(
    "role, expected",
    [
        (None, 401),
        ("legacy", 401),
        ("submitter", 403),
        ("admin", 403),
        ("reviewer", 200),
    ],
)
def test_demo_results_permissions(client, role, expected):
    """Protect the full reviewer dataset and raw audit details."""

    results = {
        "findings": [],
        "security_observations": [],
        "audit_events": [
            {
                "actor_id": "private-audit-actor",
            }
        ],
    }

    with patch(
        "app.main.run_pipeline",
        return_value=results,
    ) as pipeline:

        response = client.get(
            "/api/v1/demo/results",
            headers=headers(role),
        )

        assert response.status_code == expected

        if expected == 200:

            pipeline.assert_called_once()

            payload = response.json()

            assert payload["audit_event_count"] == 1
            assert payload["audit_visible"] is False
            assert "audit_events" not in payload

            assert (
                "private-audit-actor"
                not in response.text
            )

        else:
            pipeline.assert_not_called()


# ============================================================
# 6. RECEIPT INSPECTION PERMISSIONS
# ============================================================

@pytest.mark.parametrize(
    "role, expected",
    [
        (None, 401),
        ("legacy", 401),
        ("submitter", 403),
        ("admin", 403),
        ("reviewer", 200),
    ],
)
def test_inspection_permissions(client, role, expected):
    """Reject unauthorised inspection before PDF or AI processing."""

    inspection = {
        "claim_id": "INT-001",
        "line_id": "INT-001-L1",
        "needs_human_review": True,
        "security_observations": [
            {"rule_id": "R7"},
        ],
        "audit_events": [
            {
                "actor_id": "private-audit-actor",
            }
        ],
    }

    with patch(
        "app.main.inspect_receipt",
        return_value=inspection,
    ) as inspect:

        response = client.post(
            "/api/v1/receipts/inspect",
            headers=headers(role),
            data={
                "claim_id": "INT-001",
                "line_id": "INT-001-L1",
            },
            files={
                "file": (
                    "synthetic.pdf",
                    b"%PDF-1.4 synthetic",
                    "application/pdf",
                )
            },
        )

        assert response.status_code == expected

        if expected == 200:

            inspect.assert_called_once()

            assert (
                inspect.call_args.kwargs["ai_authorised"]
                is False
            )

            payload = response.json()

            assert payload["needs_human_review"] is True
            assert payload["audit_event_count"] == 1
            assert payload["audit_visible"] is False
            assert "audit_events" not in payload

            assert (
                payload["security_observations"]
                == inspection["security_observations"]
            )

            assert (
                response.headers["cache-control"]
                == "no-store"
            )

        else:
            inspect.assert_not_called()



# ============================================================
# 7. FINDINGS LOAD RESPONSE CONFIDENTIALITY
# ============================================================

def test_findings_load_summary_confidentiality(client):
    """Expose numerical counts without private storage metadata."""

    storage_summary = {
        "findings": 9,
        "security_observations": 1,
        "audit_events": 1,
        "internal_metadata": {
            "actor_id": "private-audit-actor",
            "details": "private-audit-marker",
        },
    }

    with (
        patch(
            "app.findings_api.persist_dataset_baselines",
            return_value=storage_summary,
        ),
    ):
        response = client.post(
            "/api/v1/findings/load",
            headers=headers("reviewer"),
        )

    assert response.status_code == 200

    assert response.json() == {
        "findings": 9,
        "security_observations": 1,
        "audit_events": 1,
        "audit_event_count": 1,
        "audit_visible": False,
    }

    assert "private-audit-actor" not in response.text
    assert "private-audit-marker" not in response.text
    assert "internal_metadata" not in response.text

    assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize(
    "invalid_count",
    [
        None,
        True,
        False,
        -1,
        1.5,
        "1",
        {},
        [],
        [{"actor_id": "private-audit-actor"}],
    ],
)
def test_findings_load_rejects_invalid_summary(
    client,
    invalid_count,
):
    """Fail closed if storage returns an invalid audit summary."""

    with (
        patch(
            "app.findings_api.persist_dataset_baselines",
            return_value={
                "findings": 9,
                "security_observations": 1,
                "audit_events": invalid_count,
            },
        ),
    ):
        response = client.post(
            "/api/v1/findings/load",
            headers=headers("reviewer"),
        )

    assert response.status_code == 500

    assert response.json() == {
        "detail": "Unable to process findings"
    }

    assert "private-audit-actor" not in response.text
    assert "Invalid storage summary" not in response.text


# ============================================================
# SHARED REVIEWER PACKET READINESS REGRESSION
# ============================================================

def packet_baseline():
    """Return synthetic verified baseline metadata."""

    return {
        "schema_version": 2,
        "evaluation_complete": True,
        "claim_id": "C01",
        "participant_id": "P-1001",
        "line_ids": ["C01-L1"],
    }


@pytest.mark.parametrize(
    "baseline_exists,expected_status",
    [
        (False, "baseline_required"),
        (True, "ready_for_review"),
    ],
)
def test_packet_shared_readiness(
    client,
    baseline_exists,
    expected_status,
):
    """Verify actual API readiness response fields."""

    baseline = (
        packet_baseline()
        if baseline_exists
        else None
    )

    with (
        patch(
            "app.findings_api.list_findings",
            return_value=[],
        ),
        patch(
            "app.findings_api.list_by_claim",
            return_value=[],
        ),
        patch(
            "app.packet_readiness.read_packet_workflow",
            return_value=(baseline, None),
        ) as metadata_reader,
    ):

        response = client.get(
            "/api/v1/claims/C01/packet?fmt=json",
            headers=headers("reviewer"),
        )

    assert response.status_code == 200

    packet = response.json()

    assert packet["status"] == expected_status
    assert packet["baseline_ready"] is baseline_exists
    assert packet["workflow_enabled"] is baseline_exists
    assert packet["finalised"] is False

    metadata_reader.assert_called_once_with("C01")


# ============================================================
# PRINTABLE HTML READINESS
# ============================================================

@pytest.mark.parametrize(
    "baseline_exists",
    [False, True],
)
def test_packet_html_readiness(
    client,
    baseline_exists,
):
    """Prevent unverified lines from appearing financially clean."""

    baseline = (
        packet_baseline()
        if baseline_exists
        else None
    )

    with (
        patch(
            "app.findings_api.list_findings",
            return_value=[],
        ),
        patch(
            "app.findings_api.list_by_claim",
            return_value=[],
        ),
        patch(
            "app.packet_readiness.read_packet_workflow",
            return_value=(baseline, None),
        ),
    ):

        response = client.get(
            "/api/v1/claims/C01/packet?fmt=html",
            headers=headers("reviewer"),
        )

    assert response.status_code == 200

    if baseline_exists:

        assert "ready_for_review" in response.text
        assert "Validation required" not in response.text

    else:

        assert "baseline_required" in response.text
        assert "Validation required" in response.text
        assert "Financial baseline validation" in response.text
        assert "<td>No findings</td>" not in response.text


# ============================================================
# OUTSTANDING FINANCIAL FINDINGS
# ============================================================

def test_packet_readiness_preserves_outstanding_findings(
    client,
):
    """A verified baseline is not equivalent to approval."""

    finding = {
        "claim_id": "C01",
        "line_id": "C01-L1",
        "rule_id": "R2",
        "error_type": "amount_mismatch",
        "state": "open",
        "explanation": "Synthetic outstanding discrepancy",
    }

    with (
        patch(
            "app.findings_api.list_findings",
            return_value=[finding],
        ),
        patch(
            "app.findings_api.list_by_claim",
            return_value=[],
        ),
        patch(
            "app.packet_readiness.read_packet_workflow",
            return_value=(packet_baseline(), None),
        ),
    ):

        response = client.get(
            "/api/v1/claims/C01/packet?fmt=json",
            headers=headers("reviewer"),
        )

    assert response.status_code == 200

    packet = response.json()

    assert packet["baseline_ready"] is True
    assert packet["status"] == "needs_correction"
    assert packet["finalised"] is False
    assert len(packet["unresolved_findings"]) == 1


# ============================================================
# HUMAN DECISION RECONCILIATION
# ============================================================

@pytest.mark.parametrize(
    "outcome",
    ["approved", "rejected"],
)
@pytest.mark.parametrize(
    "fmt",
    ["json", "html"],
)
def test_packet_final_human_outcome(
    client,
    outcome,
    fmt,
):
    """Display only reconciled persisted human outcomes."""

    decision = {
        "claim_id": "C01",
        "decision_id": "synthetic-final-decision",
        "outcome": outcome,
        "human_decision": True,
        "finalised": True,
    }

    guard = {
        "claim_id": "C01",
        "decision_id": "synthetic-final-decision",
        "outcome": outcome,
        "finalised": True,
    }

    def stored_records(collection, claim_id):

        if collection == "decisions":
            return [decision]

        return []

    with (
        patch(
            "app.findings_api.list_findings",
            return_value=[],
        ),
        patch(
            "app.findings_api.list_by_claim",
            side_effect=stored_records,
        ),
        patch(
            "app.packet_readiness.read_packet_workflow",
            return_value=(packet_baseline(), guard),
        ),
    ):

        response = client.get(
            f"/api/v1/claims/C01/packet?fmt={fmt}",
            headers=headers("reviewer"),
        )

    assert response.status_code == 200

    if fmt == "json":

        packet = response.json()

        assert packet["status"] == outcome
        assert packet["finalised"] is True
        assert packet["workflow_enabled"] is False

    else:

        assert (
            f"<span class='status'>{outcome}</span>"
            in response.text
        )


# ============================================================
# FAIL-CLOSED HTTP RECONCILIATION
# ============================================================

@pytest.mark.parametrize(
    "scenario",
    [
        "missing_guard",
        "malformed_guard",
        "missing_decision",
        "mismatched_decision",
        "non_human_decision",
        "duplicate_decision",
    ],
)
@pytest.mark.parametrize(
    "fmt",
    ["json", "html"],
)
def test_packet_reconciliation_conflict(
    client,
    scenario,
    fmt,
):
    """Inconsistent records must return 409, not 200 or 500."""

    decision = {
        "claim_id": "C01",
        "decision_id": "synthetic-final-decision",
        "outcome": "approved",
        "human_decision": True,
        "finalised": True,
    }

    guard = {
        "claim_id": "C01",
        "decision_id": "synthetic-final-decision",
        "outcome": "approved",
        "finalised": True,
    }

    decisions = [decision]

    if scenario == "missing_guard":
        guard = None

    elif scenario == "malformed_guard":
        guard["finalised"] = False

    elif scenario == "missing_decision":
        decisions = []

    elif scenario == "mismatched_decision":
        decision["decision_id"] = "private-mismatch-marker"

    elif scenario == "non_human_decision":
        decision["human_decision"] = False

    elif scenario == "duplicate_decision":
        decisions = [decision, dict(decision)]

    def stored_records(collection, claim_id):

        if collection == "decisions":
            return decisions

        return []

    with (
        patch(
            "app.findings_api.list_findings",
            return_value=[],
        ),
        patch(
            "app.findings_api.list_by_claim",
            side_effect=stored_records,
        ),
        patch(
            "app.packet_readiness.read_packet_workflow",
            return_value=(packet_baseline(), guard),
        ),
    ):

        response = client.get(
            f"/api/v1/claims/C01/packet?fmt={fmt}",
            headers=headers("reviewer"),
        )

    assert response.status_code == 409

    assert response.json()["detail"] == (
        "Claim workflow requires reconciliation"
    )

    assert "no-store" in response.headers.get(
        "cache-control", ""
    )

    assert "private-mismatch-marker" not in response.text


# ============================================================
# AUTHORISATION BEFORE METADATA ACCESS
# ============================================================

@pytest.mark.parametrize(
    "role,claim_id,expected",
    [
        (None, "C01", 401),
        ("legacy", "C01", 401),
        ("submitter", "C02", 404),
        ("second_submitter", "C01", 404),
    ],
)
def test_packet_readiness_requires_authorisation(
    client,
    role,
    claim_id,
    expected,
):
    """Unauthorised requests must never read workflow metadata."""

    with patch(
        "app.packet_readiness.read_packet_workflow",
    ) as metadata_reader:

        response = client.get(
            f"/api/v1/claims/{claim_id}/packet?fmt=json",
            headers=headers(role),
        )

    assert response.status_code == expected

    metadata_reader.assert_not_called()


# ============================================================
# SAFE STORAGE FAILURE HANDLING
# ============================================================

def test_packet_readiness_storage_failure(client):
    """Never disclose internal storage failure details."""

    with (
        patch(
            "app.findings_api.list_findings",
            return_value=[],
        ),
        patch(
            "app.findings_api.list_by_claim",
            return_value=[],
        ),
        patch(
            "app.packet_readiness.read_packet_workflow",
            side_effect=RuntimeError(
                "PRIVATE_WORKFLOW_STORAGE_DETAIL"
            ),
        ),
    ):

        response = client.get(
            "/api/v1/claims/C01/packet?fmt=json",
            headers=headers("reviewer"),
        )

    assert response.status_code == 500

    assert "PRIVATE_WORKFLOW_STORAGE_DETAIL" not in (
        response.text
    )
