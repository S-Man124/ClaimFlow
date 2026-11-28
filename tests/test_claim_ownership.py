"""Regression tests for trusted claim ownership validation."""

from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from openpyxl import Workbook

from app.security.claim_ownership import (
    OwnershipConfigurationError,
    find_claim_ownership,
    load_claim_ownership,
)


HEADERS = [
    "claim_id",
    "participant_id",
    "line_id",
]

VALID_ROWS = [
    ("C01", "P-1001", "C01-L1"),
    ("C01", "P-1001", "C01-L2"),
    ("C02", "P-1002", "C02-L1"),
]


def create_workbook(
    tmp_path,
    rows,
    *,
    headers=HEADERS,
    sheet_name="Claim_Lines",
):
    """Create an isolated synthetic workbook for testing."""

    path = tmp_path / "ownership.xlsx"

    workbook = Workbook()

    try:
        sheet = workbook.active
        sheet.title = sheet_name

        sheet.append(headers)

        for row in rows:
            sheet.append(row)

        workbook.save(path)

    finally:
        workbook.close()

    return path


# ============================================================
# 1. VALID OWNERSHIP RECORDS
# ============================================================


def test_valid_ownership_registry(tmp_path):
    path = create_workbook(tmp_path, VALID_ROWS)

    registry = load_claim_ownership(path)

    assert len(registry) == 2
    assert registry["C01"].participant_id == "P-1001"

    assert registry["C01"].line_ids == frozenset({
        "C01-L1",
        "C01-L2",
    })

    assert registry["C02"].participant_id == "P-1002"


def test_ownership_record_is_immutable(tmp_path):
    path = create_workbook(tmp_path, VALID_ROWS)

    record = load_claim_ownership(path)["C01"]

    with pytest.raises(FrozenInstanceError):
        record.participant_id = "P-9999"


def test_multiple_claims_can_have_same_owner(tmp_path):
    path = create_workbook(
        tmp_path,
        [
            ("C01", "P-1001", "C01-L1"),
            ("C02", "P-1001", "C02-L1"),
        ],
    )

    registry = load_claim_ownership(path)

    assert len(registry) == 2
    assert registry["C01"].participant_id == "P-1001"
    assert registry["C02"].participant_id == "P-1001"


def test_empty_rows_are_ignored(tmp_path):
    path = create_workbook(
        tmp_path,
        [
            VALID_ROWS[0],
            (None, None, None),
            VALID_ROWS[2],
        ],
    )

    assert len(load_claim_ownership(path)) == 2


def test_column_order_does_not_change_ownership(tmp_path):
    path = create_workbook(
        tmp_path,
        [("P-1001", "C01-L1", "C01")],
        headers=[
            "participant_id",
            "line_id",
            "claim_id",
        ],
    )

    record = load_claim_ownership(path)["C01"]

    assert record.participant_id == "P-1001"


# ============================================================
# 2. CONFLICTING OWNERSHIP AND DUPLICATE EXPENSE LINES
# ============================================================


@pytest.mark.parametrize(
    "rows",
    [
        [
            ("C01", "P-1001", "C01-L1"),
            ("C01", "P-1002", "C01-L2"),
        ],
        [
            ("C01", "P-1001", "C01-L1"),
            ("C01", "P-1001", "C01-L1"),
        ],
        [
            ("C01", "P-1001", "C01-L1"),
            ("C02", "P-1002", "C01-L1"),
        ],
    ],
)
def test_conflicting_registry_rejected(tmp_path, rows):
    """Reject the entire registry when ownership is ambiguous."""

    path = create_workbook(tmp_path, rows)

    with pytest.raises(OwnershipConfigurationError):
        load_claim_ownership(path)


# ============================================================
# 3. INVALID IDENTIFIERS
# ============================================================


@pytest.mark.parametrize("column", [0, 1, 2])
@pytest.mark.parametrize(
    "invalid_value",
    [
        None,
        "",
        " ",
        "../C01",
        "C/01",
        " C01",
        "C01 ",
        "C01\n",
        1001,
        True,
        "x" * 101,
    ],
)
def test_invalid_identifier_rejects_registry(
    tmp_path,
    column,
    invalid_value,
):
    """Reject malformed claim, participant and line identifiers."""

    row = list(VALID_ROWS[0])
    row[column] = invalid_value

    path = create_workbook(
        tmp_path,
        [row, VALID_ROWS[2]],
    )

    with pytest.raises(OwnershipConfigurationError):
        load_claim_ownership(path)


# ============================================================
# 4. INVALID WORKBOOK STRUCTURE
# ============================================================


@pytest.mark.parametrize(
    "headers",
    [
        ["claim_id", "line_id"],
        ["participant_id", "line_id"],
        ["claim_id", "participant_id"],
        [
            "claim_id",
            "participant_id",
            "line_id",
            "participant_id",
        ],
    ],
)
def test_invalid_headers_rejected(tmp_path, headers):
    path = create_workbook(
        tmp_path,
        VALID_ROWS,
        headers=headers,
    )

    with pytest.raises(OwnershipConfigurationError):
        load_claim_ownership(path)


def test_empty_registry_rejected(tmp_path):
    path = create_workbook(tmp_path, [])

    with pytest.raises(OwnershipConfigurationError):
        load_claim_ownership(path)


def test_missing_sheet_rejected(tmp_path):
    path = create_workbook(
        tmp_path,
        VALID_ROWS,
        sheet_name="Incorrect_Sheet",
    )

    with pytest.raises(OwnershipConfigurationError):
        load_claim_ownership(path)


def test_missing_workbook_rejected(tmp_path):
    with pytest.raises(OwnershipConfigurationError):
        load_claim_ownership(
            tmp_path / "missing.xlsx"
        )


def test_corrupted_workbook_rejected(tmp_path):
    path = tmp_path / "corrupted.xlsx"
    path.write_bytes(b"Invalid workbook")

    with pytest.raises(OwnershipConfigurationError):
        load_claim_ownership(path)


def test_error_message_does_not_expose_internal_path(
    tmp_path,
):
    """Configuration errors must not disclose internal paths."""

    path = tmp_path / "private-internal-path.xlsx"

    with pytest.raises(
        OwnershipConfigurationError
    ) as error:
        load_claim_ownership(path)

    assert str(error.value) == (
        "Claim ownership data unavailable"
    )

    assert str(path) not in str(error.value)


# ============================================================
# 5. CLAIM AND EXPENSE LINE LOOKUPS
# ============================================================


def test_known_claim_lookup(tmp_path):
    path = create_workbook(tmp_path, VALID_ROWS)

    record = find_claim_ownership(path, "C01")

    assert record is not None
    assert record.participant_id == "P-1001"


@pytest.mark.parametrize(
    "claim_id",
    [
        "UNKNOWN",
        "c01",
        "",
        None,
        "../C01",
        " C01",
        1001,
    ],
)
def test_unknown_or_invalid_claim_lookup(
    tmp_path,
    claim_id,
):
    path = create_workbook(tmp_path, VALID_ROWS)

    assert find_claim_ownership(
        path,
        claim_id,
    ) is None


@pytest.mark.parametrize(
    "line_id,expected",
    [
        ("C01-L1", True),
        ("C01-L2", True),
        ("C02-L1", False),
        ("UNKNOWN", False),
        ("c01-l1", False),
        ("../C01-L1", False),
        ("", False),
        (None, False),
        (1001, False),
    ],
)
def test_expense_line_membership(
    tmp_path,
    line_id,
    expected,
):
    """Prevent cross-claim expense line access."""

    path = create_workbook(tmp_path, VALID_ROWS)

    record = find_claim_ownership(path, "C01")

    assert record.contains_line(line_id) is expected


# ============================================================
# 6. ACTUAL COMPETITION DATASET
# ============================================================


def test_actual_synthetic_workbook_ownership():
    path = Path(
        "data/ClaimFlow_Synthetic_Claims.xlsx"
    )

    registry = load_claim_ownership(path)

    assert len(registry) == 10

    assert sum(
        len(record.line_ids)
        for record in registry.values()
    ) == 13

    assert len({
        record.participant_id
        for record in registry.values()
    }) == 10

    for number in range(1, 11):
        claim_id = f"C{number:02d}"
        participant_id = f"P-{1000 + number}"

        assert (
            registry[claim_id].participant_id
            == participant_id
        )
