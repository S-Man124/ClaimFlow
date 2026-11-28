"""Trusted runtime claim ownership validation.

The synthetic workbook is the authoritative ownership
source for the ClaimFlow competition MVP.

Never trust ownership information supplied by clients.
"""

from dataclasses import dataclass
from pathlib import Path

from openpyxl import load_workbook

from app.security.identity import validate_identifier


class OwnershipConfigurationError(RuntimeError):
    """Trusted ownership data could not be validated."""


@dataclass(frozen=True, slots=True)
class ClaimOwnership:
    """Immutable ownership record for a claim."""

    claim_id: str
    participant_id: str
    line_ids: frozenset[str]

    def contains_line(self, line_id: str) -> bool:
        """Verify that an expense line belongs to this claim."""

        try:
            validate_identifier(line_id, "line_id")
        except (ValueError, TypeError):
            return False

        return line_id in self.line_ids


def load_claim_ownership(
    workbook_path: str | Path,
) -> dict[str, ClaimOwnership]:
    """Validate and load the complete ownership registry.

    Reject ambiguous ownership, invalid identifiers,
    duplicate expense lines and incomplete datasets.
    """

    workbook = None

    try:
        workbook = load_workbook(
            workbook_path,
            read_only=True,
            data_only=True,
        )

        sheet = workbook["Claim_Lines"]

        rows = iter(sheet.values)
        headers = next(rows)

        required = (
            "claim_id",
            "participant_id",
            "line_id",
        )

        # Required columns must exist exactly once.
        for column in required:
            if headers.count(column) != 1:
                raise ValueError("Invalid ownership columns")

        indexes = {
            column: headers.index(column)
            for column in required
        }

        owners = {}
        claim_lines = {}
        seen_lines = set()

        for values in rows:

            # Ignore completely empty rows.
            if all(value is None for value in values):
                continue

            claim_id = values[indexes["claim_id"]]
            participant_id = values[indexes["participant_id"]]
            line_id = values[indexes["line_id"]]

            # Validate identifiers without normalising them.
            validate_identifier(claim_id, "claim_id")
            validate_identifier(
                participant_id,
                "participant_id",
            )
            validate_identifier(line_id, "line_id")

            # Expense lines must be globally unique.
            if line_id in seen_lines:
                raise ValueError("Duplicate expense line")

            seen_lines.add(line_id)

            # Every expense line within a claim must
            # belong to the same participant.
            if claim_id in owners:

                if owners[claim_id] != participant_id:
                    raise ValueError(
                        "Conflicting claim ownership"
                    )

            else:
                owners[claim_id] = participant_id
                claim_lines[claim_id] = set()

            claim_lines[claim_id].add(line_id)

        if not owners:
            raise ValueError("Empty ownership registry")

        return {
            claim_id: ClaimOwnership(
                claim_id=claim_id,
                participant_id=participant_id,
                line_ids=frozenset(claim_lines[claim_id]),
            )
            for claim_id, participant_id in owners.items()
        }

    except Exception:
        # Never expose internal paths or workbook contents.
        raise OwnershipConfigurationError(
            "Claim ownership data unavailable"
        ) from None

    finally:
        if workbook is not None:
            workbook.close()


def find_claim_ownership(
    workbook_path: str | Path,
    claim_id: str,
) -> ClaimOwnership | None:
    """Retrieve ownership from validated server-side data."""

    try:
        validate_identifier(claim_id, "claim_id")
    except (ValueError, TypeError):
        return None

    registry = load_claim_ownership(workbook_path)

    return registry.get(claim_id)
