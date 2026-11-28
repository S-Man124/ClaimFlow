"""Trusted financial context for participant correction processing."""

from dataclasses import dataclass
from datetime import date
from pathlib import Path

from openpyxl import load_workbook

from app.claimflow_rules import START_DATE, END_DATE

from app.currency_validation import validate_money

from app.security.claim_ownership import ClaimOwnership


# ============================================================
# 1. DOMAIN EXCEPTIONS AND IMMUTABLE FINANCIAL CONTEXT
# ============================================================

class CorrectionContextError(RuntimeError):
    """Trusted financial context could not be established."""


@dataclass(frozen=True, slots=True)
class CorrectionContext:
    """Server-controlled financial information."""

    claim_id: str
    line_id: str
    participant_id: str
    claimed_amount: str
    claim_currency: str
    programme_start: date
    programme_end: date


# ============================================================
# 2. LOAD TRUSTED CLAIM FINANCIAL INFORMATION
# ============================================================

def load_correction_context(
    workbook_path: str | Path,
    *,
    ownership: ClaimOwnership,
    line_id: str,
) -> CorrectionContext:
    """Load financial context from the trusted competition dataset.

    Ownership must originate from the server-side ownership
    registry after authentication and authorisation.

    Never accept claimed amounts or programme configuration
    directly from participant request data.
    """

    if not isinstance(ownership, ClaimOwnership):

        raise CorrectionContextError(
            "Trusted claim context unavailable"
        )

    if not ownership.contains_line(line_id):

        raise CorrectionContextError(
            "Trusted claim context unavailable"
        )

    workbook = None

    try:

        workbook = load_workbook(
            workbook_path,
            read_only=True,
            data_only=True,
        )

        rows = workbook["Claim_Lines"].iter_rows(
            values_only=True
        )

        headers = next(rows)

        required = {
            "claim_id",
            "line_id",
            "participant_id",
            "claimed_amount_usd",
        }

        # Reject missing or duplicated required columns.

        if any(
            headers.count(field) != 1
            for field in required
        ):

            raise ValueError("Invalid workbook schema")

        matches = []

        for row in rows:

            record = dict(zip(headers, row))

            if record.get("line_id") == line_id:

                matches.append(record)

        # Never silently select one of multiple matching lines.

        if len(matches) != 1:

            raise ValueError("Invalid claim line records")

        record = matches[0]

        # Independently verify ownership consistency.

        if (
            record["claim_id"] != ownership.claim_id
            or record["participant_id"] != ownership.participant_id
        ):

            raise ValueError("Claim ownership mismatch")

        raw_amount = record["claimed_amount_usd"]

        if (
            isinstance(raw_amount, bool)
            or not isinstance(raw_amount, (int, float, str))
        ):

            raise ValueError("Invalid claimed amount")

        # The competition workbook explicitly denominates
        # its claimed amounts in USD.
        #
        # Future programmes may supply another trusted
        # ISO 4217 currency through their configuration.

        currency = "USD"

        amount = validate_money(
            str(raw_amount),
            currency,
            transaction_date=START_DATE,
        )

        return CorrectionContext(
            claim_id=ownership.claim_id,
            line_id=line_id,
            participant_id=ownership.participant_id,
            claimed_amount=str(amount),
            claim_currency=currency,
            programme_start=START_DATE,
            programme_end=END_DATE,
        )

    except Exception:

        # Do not expose internal paths or workbook contents.

        raise CorrectionContextError(
            "Trusted claim context unavailable"
        ) from None

    finally:

        if workbook is not None:

            workbook.close()
