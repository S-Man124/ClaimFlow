"""Regression tests for trusted correction financial context."""

from dataclasses import FrozenInstanceError
from datetime import date
from pathlib import Path

import pytest

from openpyxl import Workbook

from app.correction_context import (
    CorrectionContextError,
    load_correction_context,
)

from app.security.claim_ownership import (
    ClaimOwnership,
    load_claim_ownership,
)


DATA_FILE = (
    Path(__file__).resolve().parents[1]
    / "data"
    / "ClaimFlow_Synthetic_Claims.xlsx"
)


# ============================================================
# 1. ACTUAL COMPETITION DATASET VALIDATION
# ============================================================

@pytest.mark.parametrize(
    "claim_id,line_id",
    [
        ("C01", "C01-L1"),
        ("C02", "C02-L1"),
        ("C02", "C02-L2"),
        ("C03", "C03-L1"),
        ("C04", "C04-L1"),
        ("C04", "C04-L2"),
        ("C05", "C05-L1"),
        ("C06", "C06-L1"),
        ("C07", "C07-L1"),
        ("C08", "C08-L1"),
        ("C09", "C09-L1"),
        ("C09", "C09-L2"),
        ("C10", "C10-L1"),
    ],
)
def test_actual_claim_context(claim_id, line_id):

    registry = load_claim_ownership(DATA_FILE)

    context = load_correction_context(
        DATA_FILE,
        ownership=registry[claim_id],
        line_id=line_id,
    )

    assert context.claim_id == claim_id

    assert context.line_id == line_id

    assert context.participant_id == (
        registry[claim_id].participant_id
    )

    assert context.claim_currency == "USD"

    assert context.programme_start == date(2026, 9, 1)

    assert context.programme_end == date(2026, 10, 31)

    assert isinstance(context.claimed_amount, str)


# ============================================================
# 2. EXACT ORIGINAL FINANCIAL VALUES
# ============================================================

@pytest.mark.parametrize(
    "claim_id,line_id,amount",
    [
        ("C03", "C03-L1", "60.00"),
        ("C04", "C04-L2", "210.00"),
        ("C05", "C05-L1", "900.00"),
        ("C06", "C06-L1", "75.50"),
        ("C09", "C09-L1", "650.00"),
        ("C09", "C09-L2", "40.00"),
        ("C10", "C10-L1", "95.00"),
    ],
)
def test_exact_claimed_amount(claim_id, line_id, amount):

    registry = load_claim_ownership(DATA_FILE)

    context = load_correction_context(
        DATA_FILE,
        ownership=registry[claim_id],
        line_id=line_id,
    )

    assert context.claimed_amount == amount


# ============================================================
# 3. OWNERSHIP AND CLAIM CONTEXT PROTECTION
# ============================================================

@pytest.mark.parametrize(
    "line_id",
    [
        "C06-L1",
        "UNKNOWN",
        "../C05-L1",
        "",
        None,
    ],
)
def test_foreign_or_invalid_line(line_id):

    registry = load_claim_ownership(DATA_FILE)

    with pytest.raises(CorrectionContextError):

        load_correction_context(
            DATA_FILE,
            ownership=registry["C05"],
            line_id=line_id,
        )


def test_inconsistent_participant():

    ownership = ClaimOwnership(
        claim_id="C05",
        participant_id="P-1006",
        line_ids=frozenset({"C05-L1"}),
    )

    with pytest.raises(CorrectionContextError):

        load_correction_context(
            DATA_FILE,
            ownership=ownership,
            line_id="C05-L1",
        )


def test_inconsistent_claim():

    ownership = ClaimOwnership(
        claim_id="C06",
        participant_id="P-1005",
        line_ids=frozenset({"C05-L1"}),
    )

    with pytest.raises(CorrectionContextError):

        load_correction_context(
            DATA_FILE,
            ownership=ownership,
            line_id="C05-L1",
        )


def test_invalid_ownership():

    with pytest.raises(CorrectionContextError):

        load_correction_context(
            DATA_FILE,
            ownership=None,
            line_id="C05-L1",
        )


def test_context_is_immutable():

    registry = load_claim_ownership(DATA_FILE)

    context = load_correction_context(
        DATA_FILE,
        ownership=registry["C05"],
        line_id="C05-L1",
    )

    with pytest.raises(FrozenInstanceError):

        context.claimed_amount = "1.00"


# ============================================================
# 4. CORRUPTED TRUSTED WORKBOOK DATA
# ============================================================

HEADERS = [
    "claim_id",
    "line_id",
    "participant_id",
    "claimed_amount_usd",
]


def make_workbook(tmp_path, headers, rows):

    path = tmp_path / "synthetic_claims.xlsx"

    workbook = Workbook()

    sheet = workbook.active

    sheet.title = "Claim_Lines"

    sheet.append(headers)

    for row in rows:

        sheet.append(row)

    workbook.save(path)

    workbook.close()

    return path


def synthetic_ownership():

    return ClaimOwnership(
        claim_id="C05",
        participant_id="P-1005",
        line_ids=frozenset({"C05-L1"}),
    )


@pytest.mark.parametrize(
    "amount",
    [
        None,
        True,
        -900,
        "NaN",
        "Infinity",
        "900.001",
        "unknown",
    ],
)
def test_invalid_trusted_amount(tmp_path, amount):

    path = make_workbook(
        tmp_path,
        HEADERS,
        [["C05", "C05-L1", "P-1005", amount]],
    )

    with pytest.raises(CorrectionContextError):

        load_correction_context(
            path,
            ownership=synthetic_ownership(),
            line_id="C05-L1",
        )


def test_duplicate_claim_line(tmp_path):

    row = ["C05", "C05-L1", "P-1005", 900]

    path = make_workbook(
        tmp_path,
        HEADERS,
        [row, row],
    )

    with pytest.raises(CorrectionContextError):

        load_correction_context(
            path,
            ownership=synthetic_ownership(),
            line_id="C05-L1",
        )


def test_missing_required_column(tmp_path):

    path = make_workbook(
        tmp_path,
        HEADERS[:-1],
        [["C05", "C05-L1", "P-1005"]],
    )

    with pytest.raises(CorrectionContextError):

        load_correction_context(
            path,
            ownership=synthetic_ownership(),
            line_id="C05-L1",
        )


def test_duplicate_required_column(tmp_path):

    path = make_workbook(
        tmp_path,
        HEADERS + ["claimed_amount_usd"],
        [["C05", "C05-L1", "P-1005", 900, 1]],
    )

    with pytest.raises(CorrectionContextError):

        load_correction_context(
            path,
            ownership=synthetic_ownership(),
            line_id="C05-L1",
        )


def test_missing_workbook(tmp_path):

    with pytest.raises(CorrectionContextError) as error:

        load_correction_context(
            tmp_path / "private_missing_file.xlsx",
            ownership=synthetic_ownership(),
            line_id="C05-L1",
        )

    assert str(error.value) == (
        "Trusted claim context unavailable"
    )
