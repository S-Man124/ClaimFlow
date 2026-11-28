"""Trusted baseline inventory for human claim finalisation.

The inventory is derived exclusively from the server-controlled
synthetic workbook and deterministic validation pipeline.

It does not approve claims, modify findings or write to Firestore.
"""

import hashlib
from pathlib import Path

from app.claimflow_pipeline import run_pipeline
from app.security.claim_ownership import load_claim_ownership


# ============================================================
# 1. DOMAIN EXCEPTION
# ============================================================

class BaselineInventoryError(RuntimeError):
    """Trusted baseline evaluation could not be established."""


# ============================================================
# 2. TRUSTED DATASET FINGERPRINT
# ============================================================

def dataset_fingerprint(workbook_path: str | Path) -> str:
    """Calculate the SHA-256 fingerprint of the trusted workbook."""

    digest = hashlib.sha256()

    with Path(workbook_path).open("rb") as workbook:

        while chunk := workbook.read(64 * 1024):

            digest.update(chunk)

    return digest.hexdigest()


# ============================================================
# 3. BUILD COMPLETE CLAIM BASELINE INVENTORY
# ============================================================

def build_baseline_inventory(
    workbook_path: str | Path,
) -> dict:
    """Evaluate every trusted claim, including claims without findings.

    Reject unexpected claim identities, foreign expense lines,
    duplicate records and unsupported financial rules.
    """

    try:

        fingerprint = dataset_fingerprint(workbook_path)

        ownership = load_claim_ownership(workbook_path)

        results = run_pipeline(workbook_path)

        # Include clean claims explicitly rather than inferring
        # their existence from an empty findings collection.

        claims = {
            claim_id: {
                "claim_id": claim_id,
                "participant_id": record.participant_id,
                "line_ids": sorted(record.line_ids),
                "findings": {},
                "security_observations": {},
                "audit_events": [],
            }
            for claim_id, record in ownership.items()
        }

        # ----------------------------------------------------
        # Validate expected financial findings.
        # ----------------------------------------------------

        for finding in results["findings"]:

            claim_id = finding["claim_id"]
            line_id = finding["line_id"]
            rule_id = finding["rule_id"]

            if (
                claim_id not in ownership
                or not ownership[claim_id].contains_line(line_id)
                or rule_id not in {"R1", "R2", "R3"}
            ):
                raise ValueError("Invalid baseline finding identity")

            if type(finding.get("needs_human_review")) is not bool:
                raise ValueError("Invalid human review flag")

            finding_id = f"{line_id}-{rule_id}"

            expected = claims[claim_id]["findings"]

            if finding_id in expected:

                raise ValueError("Duplicate baseline finding")

            expected[finding_id] = dict(finding)

        # ----------------------------------------------------
        # Validate expected security observations.
        # ----------------------------------------------------

        for observation in results["security_observations"]:

            claim_id = observation["claim_id"]
            line_id = observation["line_id"]

            observation_type = observation["observation_type"]

            if (
                claim_id not in ownership
                or not ownership[claim_id].contains_line(line_id)
                or observation.get("rule_id") != "R7"
                or not isinstance(observation_type, str)
                or not observation_type
                or "/" in observation_type
            ):
                raise ValueError("Invalid security observation")

            observation_id = f"{line_id}-{observation_type}"

            expected = claims[claim_id]["security_observations"]

            if observation_id in expected:

                raise ValueError("Duplicate security observation")

            expected[observation_id] = dict(observation)

        # ----------------------------------------------------
        # Detect workbook changes during baseline evaluation.
        # ----------------------------------------------------

        # Associate scanner-generated audit events with their
        # trusted claim and security observation.

        seen_events = set()
        audited_observations = set()

        for event in results["audit_events"]:

            claim_id = event["claim_id"]
            event_id = event["event_id"]
            details = event["details"]

            if (
                claim_id not in claims
                or event.get("event_type")
                != "SUSPICIOUS_DOCUMENT_DETECTED"
                or event.get("actor_id")
                != "claimflow_security_scanner"
                or not isinstance(event_id, str)
                or not event_id
                or "/" in event_id
                or event_id in seen_events
                or details.get("rule_id") != "R7"
            ):
                raise ValueError("Invalid baseline audit event")

            observation_id = (
                f"{details['line_id']}-"
                f"{details['observation_type']}"
            )

            observation = claims[claim_id][
                "security_observations"
            ].get(observation_id)

            observation_key = (claim_id, observation_id)

            if (
                observation is None
                or observation_key in audited_observations
                or details.get("document_file")
                != observation.get("document_file")
            ):
                raise ValueError("Unmatched security audit event")

            seen_events.add(event_id)
            audited_observations.add(observation_key)

            claims[claim_id]["audit_events"].append(dict(event))

        expected_observations = {
            (claim_id, observation_id)
            for claim_id, claim in claims.items()
            for observation_id in claim["security_observations"]
        }

        if audited_observations != expected_observations:

            raise ValueError("Incomplete security audit inventory")

        if dataset_fingerprint(workbook_path) != fingerprint:

            raise ValueError("Dataset changed during evaluation")

        return {
            "schema_version": 1,
            "dataset_sha256": fingerprint,
            "claim_count": len(claims),
            "line_count": sum(
                len(claim["line_ids"])
                for claim in claims.values()
            ),
            "finding_count": sum(
                len(claim["findings"])
                for claim in claims.values()
            ),
            "security_observation_count": sum(
                len(claim["security_observations"])
                for claim in claims.values()
            ),
            "claims": claims,
        }

    except Exception:

        # Do not expose private workbook content or paths.

        raise BaselineInventoryError(
            "Trusted baseline evaluation unavailable"
        ) from None
