"""Regression tests for shared packet workflow readiness."""

from copy import deepcopy
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.packet_readiness import assess_packet_readiness


# ============================================================
# 1. SYNTHETIC WORKFLOW FIXTURES
# ============================================================

@pytest.fixture
def context():

    return SimpleNamespace(
        ownership=SimpleNamespace(
            participant_id="P-1001",
            line_ids=frozenset({"C01-L1"}),
        ),
        packet={
            "claim_id": "C01",
            "status": "ready_for_review",
            "decisions": [],
        },
        baseline={
            "schema_version": 2,
            "evaluation_complete": True,
            "claim_id": "C01",
            "participant_id": "P-1001",
            "line_ids": ["C01-L1"],
        },
    )


def finalised_records(context, outcome="approved"):
    """Create matching synthetic human decision records."""

    packet = deepcopy(context.packet)

    decision = {
        "claim_id": "C01",
        "decision_id": "synthetic-decision",
        "outcome": outcome,
        "finalised": True,
        "human_decision": True,
    }

    guard = {
        "claim_id": "C01",
        "decision_id": "synthetic-decision",
        "outcome": outcome,
        "finalised": True,
    }

    packet["decisions"] = [decision]

    return packet, guard


# ============================================================
# 2. BASELINE READINESS
# ============================================================

def test_missing_baseline(context):

    result = assess_packet_readiness(
        context.packet,
        context.ownership,
        None,
        None,
    )

    assert result == {
        "baseline_ready": False,
        "finalised": False,
        "status": "baseline_required",
        "workflow_enabled": False,
    }


def test_verified_clean_baseline(context):

    result = assess_packet_readiness(
        context.packet,
        context.ownership,
        context.baseline,
        None,
    )

    assert result == {
        "baseline_ready": True,
        "finalised": False,
        "status": "ready_for_review",
        "workflow_enabled": True,
    }


@pytest.mark.parametrize(
    "field,value",
    [
        ("schema_version", 1),
        ("evaluation_complete", False),
        ("evaluation_complete", 1),
        ("claim_id", "C02"),
        ("participant_id", "P-9999"),
        ("line_ids", []),
        ("line_ids", ["C02-L1"]),
    ],
)
def test_invalid_baseline(context, field, value):

    context.baseline[field] = value

    result = assess_packet_readiness(
        context.packet,
        context.ownership,
        context.baseline,
        None,
    )

    assert result["baseline_ready"] is False
    assert result["workflow_enabled"] is False
    assert result["status"] == "baseline_required"


def test_outstanding_findings_preserved(context):

    context.packet["status"] = "needs_correction"

    result = assess_packet_readiness(
        context.packet,
        context.ownership,
        context.baseline,
        None,
    )

    assert result["status"] == "needs_correction"
    assert result["finalised"] is False


# ============================================================
# 3. HUMAN FINAL DECISIONS
# ============================================================

@pytest.mark.parametrize(
    "outcome",
    ["approved", "rejected"],
)
def test_valid_final_decision(context, outcome):

    packet, guard = finalised_records(
        context,
        outcome,
    )

    result = assess_packet_readiness(
        packet,
        context.ownership,
        context.baseline,
        guard,
    )

    assert result["status"] == outcome
    assert result["finalised"] is True
    assert result["workflow_enabled"] is False


def test_historical_decision_preserved(context):

    packet, guard = finalised_records(context)

    result = assess_packet_readiness(
        packet,
        context.ownership,
        None,
        guard,
    )

    assert result["status"] == "approved"
    assert result["baseline_ready"] is False
    assert result["workflow_enabled"] is False


# ============================================================
# 4. MALFORMED FINALISATION GUARDS
# ============================================================

@pytest.mark.parametrize(
    "field,value",
    [
        ("claim_id", "C02"),
        ("finalised", False),
        ("finalised", 1),
        ("outcome", "unknown"),
        ("decision_id", None),
        ("decision_id", ""),
        ("decision_id", "different-decision"),
    ],
)
def test_invalid_guard(context, field, value):

    packet, guard = finalised_records(context)

    guard[field] = value

    with pytest.raises(HTTPException) as error:

        assess_packet_readiness(
            packet,
            context.ownership,
            context.baseline,
            guard,
        )

    assert error.value.status_code == 409


# ============================================================
# 5. INCONSISTENT HUMAN DECISIONS
# ============================================================

@pytest.mark.parametrize(
    "field,value",
    [
        ("claim_id", "C02"),
        ("decision_id", "different-decision"),
        ("outcome", "rejected"),
        ("finalised", False),
        ("human_decision", False),
        ("human_decision", 1),
    ],
)
def test_invalid_decision(context, field, value):

    packet, guard = finalised_records(context)

    packet["decisions"][0][field] = value

    with pytest.raises(HTTPException) as error:

        assess_packet_readiness(
            packet,
            context.ownership,
            context.baseline,
            guard,
        )

    assert error.value.status_code == 409


@pytest.mark.parametrize("count", [0, 2])
def test_incorrect_decision_count(context, count):

    packet, guard = finalised_records(context)

    packet["decisions"] *= count

    with pytest.raises(HTTPException) as error:

        assess_packet_readiness(
            packet,
            context.ownership,
            context.baseline,
            guard,
        )

    assert error.value.status_code == 409


def test_decision_without_guard(context):

    packet, _ = finalised_records(context)

    with pytest.raises(HTTPException) as error:

        assess_packet_readiness(
            packet,
            context.ownership,
            context.baseline,
            None,
        )

    assert error.value.status_code == 409


# ============================================================
# 6. READ-ONLY BEHAVIOUR
# ============================================================

def test_assessment_does_not_mutate_records(context):

    packet, guard = finalised_records(context)

    original = deepcopy(
        (packet, context.baseline, guard)
    )

    assess_packet_readiness(
        packet,
        context.ownership,
        context.baseline,
        guard,
    )

    assert (
        packet,
        context.baseline,
        guard,
    ) == original
