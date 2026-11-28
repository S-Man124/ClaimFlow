"""Tests for role-based and resource-level authorisation."""

import pytest

from app.security.authorisation import (
    can_access_claim,
    can_access_dataset,
    can_perform_action,
)

from app.security.identity import AuthenticatedIdentity

from app.security.permissions import Action, Role


# ============================================================
# SYNTHETIC AUTHENTICATED IDENTITIES
# ============================================================

SUBMITTER = AuthenticatedIdentity(
    actor_id="submitter-test",
    role=Role.SUBMITTER,
    participant_id="P-1001",
)

REVIEWER = AuthenticatedIdentity(
    actor_id="reviewer-test",
    role=Role.REVIEWER,
)

ADMIN = AuthenticatedIdentity(
    actor_id="admin-test",
    role=Role.ADMIN,
)


# ============================================================
# 1. ROLE PERMISSION MATRIX
# ============================================================

EXPECTED_PERMISSIONS = [
    (
        SUBMITTER,
        {
            Action.UPLOAD,
            Action.VIEW,
            Action.CORRECT,
        },
    ),
    (
        REVIEWER,
        {
            Action.VIEW,
            Action.REVIEW,
            Action.APPROVE,
            Action.REJECT,
            Action.INSPECT,
            Action.LOAD_FINDINGS,
        },
    ),
    (
        ADMIN,
        {
            Action.VIEW,
            Action.VIEW_AUDIT,
        },
    ),
]


@pytest.mark.parametrize(
    "identity,allowed",
    EXPECTED_PERMISSIONS,
)
@pytest.mark.parametrize("action", list(Action))
def test_complete_role_permission_matrix(
    identity,
    allowed,
    action,
):
    """Every role/action combination must match policy."""

    assert can_perform_action(
        identity,
        action,
    ) is (action in allowed)


# ============================================================
# 2. PARTICIPANT OWNERSHIP
# ============================================================

@pytest.mark.parametrize(
    "action",
    [
        Action.VIEW,
        Action.UPLOAD,
        Action.CORRECT,
    ],
)
def test_submitter_can_access_own_claim(action):
    assert can_access_claim(
        SUBMITTER,
        action,
        owner_participant_id="P-1001",
    )


@pytest.mark.parametrize(
    "action",
    list(Action),
)
def test_submitter_cannot_access_another_claim(action):
    assert not can_access_claim(
        SUBMITTER,
        action,
        owner_participant_id="P-1002",
    )


@pytest.mark.parametrize(
    "action",
    [
        Action.REVIEW,
        Action.APPROVE,
        Action.REJECT,
        Action.INSPECT,
        Action.VIEW_AUDIT,
        Action.LOAD_FINDINGS,
    ],
)
def test_ownership_does_not_grant_privileged_actions(action):
    assert not can_access_claim(
        SUBMITTER,
        action,
        owner_participant_id="P-1001",
    )


# ============================================================
# 3. REVIEWER AND ADMINISTRATOR SEPARATION
# ============================================================

@pytest.mark.parametrize(
    "owner",
    ["P-1001", "P-1002", "P-1010"],
)
@pytest.mark.parametrize(
    "action",
    [
        Action.VIEW,
        Action.REVIEW,
        Action.APPROVE,
        Action.REJECT,
        Action.INSPECT,
    ],
)
def test_reviewer_can_access_claim_for_permitted_action(
    owner,
    action,
):
    assert can_access_claim(
        REVIEWER,
        action,
        owner_participant_id=owner,
    )


@pytest.mark.parametrize(
    "action",
    [
        Action.UPLOAD,
        Action.CORRECT,
        Action.VIEW_AUDIT,
        Action.LOAD_FINDINGS,
    ],
)
def test_reviewer_claim_scope_restrictions(action):
    assert not can_access_claim(
        REVIEWER,
        action,
        owner_participant_id="P-1001",
    )


@pytest.mark.parametrize(
    "action",
    [
        Action.VIEW,
        Action.VIEW_AUDIT,
    ],
)
def test_admin_can_view_claim_and_audit(action):
    assert can_access_claim(
        ADMIN,
        action,
        owner_participant_id="P-1010",
    )


@pytest.mark.parametrize(
    "action",
    [
        Action.UPLOAD,
        Action.CORRECT,
        Action.REVIEW,
        Action.APPROVE,
        Action.REJECT,
        Action.INSPECT,
        Action.LOAD_FINDINGS,
    ],
)
def test_admin_cannot_perform_operational_actions(action):
    assert not can_access_claim(
        ADMIN,
        action,
        owner_participant_id="P-1001",
    )


# ============================================================
# 4. DATASET-LEVEL ACCESS
# ============================================================

@pytest.mark.parametrize(
    "identity,allowed",
    [
        (SUBMITTER, set()),
        (
            REVIEWER,
            {
                Action.VIEW,
                Action.LOAD_FINDINGS,
            },
        ),
        (
            ADMIN,
            {
                Action.VIEW,
                Action.VIEW_AUDIT,
            },
        ),
    ],
)
@pytest.mark.parametrize("action", list(Action))
def test_complete_dataset_permission_matrix(
    identity,
    allowed,
    action,
):
    assert can_access_dataset(
        identity,
        action,
    ) is (action in allowed)


# ============================================================
# 5. FAIL-CLOSED OWNERSHIP VALIDATION
# ============================================================

@pytest.mark.parametrize(
    "identity",
    [SUBMITTER, REVIEWER, ADMIN],
)
@pytest.mark.parametrize(
    "owner",
    [
        None,
        "",
        " ",
        " P-1001",
        "P-1001 ",
        "P/1001",
        "../P-1001",
        "P-1001\n",
        1001,
        True,
        "x" * 101,
    ],
)
def test_invalid_claim_ownership_denies_access(
    identity,
    owner,
):
    assert not can_access_claim(
        identity,
        Action.VIEW,
        owner_participant_id=owner,
    )


# ============================================================
# 6. UNTRUSTED IDENTITY AND ACTION VALUES
# ============================================================

@pytest.mark.parametrize(
    "identity",
    [
        None,
        "reviewer",
        {"role": "reviewer"},
        {"role": "admin"},
        Role.REVIEWER,
        True,
    ],
)
def test_untrusted_identity_denied(identity):
    assert not can_perform_action(
        identity,
        Action.VIEW,
    )

    assert not can_access_claim(
        identity,
        Action.VIEW,
        owner_participant_id="P-1001",
    )

    assert not can_access_dataset(
        identity,
        Action.VIEW,
    )


@pytest.mark.parametrize(
    "action",
    [
        None,
        "",
        "view",
        "approve",
        "delete",
        "superadmin",
        True,
        [],
    ],
)
def test_invalid_action_denied(action):
    assert not can_perform_action(
        REVIEWER,
        action,
    )

    assert not can_access_claim(
        REVIEWER,
        action,
        owner_participant_id="P-1001",
    )

    assert not can_access_dataset(
        REVIEWER,
        action,
    )


def test_ownership_comparison_is_case_sensitive():
    assert not can_access_claim(
        SUBMITTER,
        Action.VIEW,
        owner_participant_id="p-1001",
    )
