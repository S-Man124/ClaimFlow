# ClaimFlow API Integration Guide

**Status:** MVP release candidate

**Updated:** 28 November 2026

**Backend:** Python and FastAPI

## 1. Overview

ClaimFlow provides authenticated reimbursement validation,
advisory AI-assisted receipt inspection, participant
corrections, human review and final financial decisions.

The application preserves original financial evidence and
maintains attributed workflow history.

Automated validation and AI output cannot independently
approve or reject reimbursement claims.

## 2. Local Development

See the repository README for environment preparation,
dependency installation and application startup.

The authorised synthetic workbook must be available at:

    data/ClaimFlow_Synthetic_Claims.xlsx

The local acceptance environment uses an isolated
Firestore emulator project.

The examples in this guide assume:

    http://127.0.0.1:8000

Adjust the base URL to match the configured local server.

## 3. REST API Authentication

Protected REST endpoints require exactly one individual
X-API-Key request header.

The credential identifies an authenticated actor whose
role and participant associations are established by
trusted server configuration.

Shared development-key fallback is not permitted for
protected individual endpoints.

Missing, invalid or duplicate credential headers
return HTTP 401.

Never place credentials in URLs, source files,
documentation, screenshots or committed configuration.

## 4. Authorisation

| Action | Submitter | Reviewer | Admin |
|---|---|---|---|
| View | Yes | Yes | Yes |
| Upload | Yes | No | No |
| Correct | Yes | No | No |
| Review | No | Yes | No |
| Approve | No | Yes | No |
| Reject | No | Yes | No |
| Inspect | No | Yes | No |
| Load findings | No | Yes | No |
| View audit | No | No | Yes |

Permissions are subject to trusted claim ownership
and endpoint-specific restrictions.

An unknown or inaccessible claim returns HTTP 404.

The administrator role does not independently grant
financial review or decision authority.

## 5. Application Entry Points

| Method | Path | Purpose |
|---|---|---|
| GET | /health | Application health |
| GET | /login | Browser authentication page |
| POST | /login | Establish browser session |
| POST | /logout | End browser session |
| GET | /dashboard | Authenticated reviewer dashboard |
| POST | /dashboard/receipts/inspect | Browser receipt inspection |

Browser authentication uses signed identity-bound
sessions.

Protected browser workflow mutations require CSRF
verification.

## 6. REST Endpoint Reference

| Method | Path | Purpose |
|---|---|---|
| GET | /api/v1/demo/results | Synthetic evaluation |
| POST | /api/v1/receipts/inspect | Advisory receipt inspection |
| POST | /api/v1/findings/load | Initialise financial baselines |
| GET | /api/v1/findings | Retrieve authorised findings |
| GET | /api/v1/claims/{claim_id}/packet | Reviewer packet |
| POST | /api/v1/claims/{claim_id}/corrections | Submit correction |
| POST | /api/v1/claims/{claim_id}/corrections/evidence | Upload replacement evidence |
| GET | /api/v1/claims/{claim_id}/evidence/{evidence_id} | Retrieve evidence |
| POST | /api/v1/claims/{claim_id}/reviews/preview | Preview human review |
| POST | /api/v1/claims/{claim_id}/reviews | Submit human review |
| POST | /api/v1/claims/{claim_id}/decisions/preview | Preview human decision |
| POST | /api/v1/claims/{claim_id}/decisions | Finalise human decision |

The demo results and receipt inspection endpoints
require an authenticated reviewer.

Correction and replacement evidence operations require
the appropriate submitter permissions.

Human review and decision operations require an
authorised reviewer.

## 7. Financial Baseline and Findings

POST /api/v1/findings/load

Initialises verified financial baselines using the
authorised synthetic dataset.

This operation requires LOAD_FINDINGS permission.

GET /api/v1/findings

Accepts an optional claim_id query parameter.

Findings retrieval remains subject to dataset-level
or claim-level access controls.

The deterministic financial baseline evaluates:

- R1: Required supporting receipt or invoice.
- R2: Exact financial amount agreement.
- R3: Eligible receipt date.

Security observations are separate from the financial
finding count.

R4 and R5 remain programme preconditions rather than
independently evaluated automated MVP findings.

R6 preserves human decision authority.

R7 treats uploaded document instructions as untrusted.

## 8. Advisory Receipt Inspection

POST /api/v1/receipts/inspect

Content type: multipart/form-data.

| Field | Type | Required |
|---|---|---|
| claim_id | String, 1-100 characters | Yes |
| line_id | String, 1-100 characters | Yes |
| file | Uploaded PDF | Yes |
| ai_authorised | Optional list of strings | No |

The endpoint requires reviewer authentication and
claim-level inspection permission.

AI inspection remains advisory and subject to the
application's authorisation and document security checks.

A successful inspection does not independently resolve
a financial finding or approve a claim.

## 9. Participant Corrections

POST /api/v1/claims/{claim_id}/corrections

Content type: application/json.

The request must conform to CorrectionRequest,
documented in the generated schema appendix.

A successful correction submission returns HTTP 201.

The correction workflow preserves original evidence.

Submitting a correction does not independently resolve
the associated finding.

## 10. Replacement Evidence

POST /api/v1/claims/{claim_id}/corrections/evidence

Submits replacement PDF evidence for an authorised
financial correction.

Content type: multipart/form-data.

Exactly four fields are required:

| Field | Constraint |
|---|---|
| line_id | 1-100 characters; valid line identifier |
| rule_id | R1, R2 or R3 |
| explanation | 1-2000 characters |
| file | Non-empty PDF, maximum 5 MB |

Duplicate fields and unexpected parameters are rejected.

The operation requires CORRECT and UPLOAD permissions.

Successful submission returns HTTP 201.

The replacement evidence is retained separately from
the original financial baseline.

Automated financial rechecking is advisory.

A successful recheck still requires an authorised
human review.

GET /api/v1/claims/{claim_id}/evidence/{evidence_id}

Retrieves retained evidence subject to claim access
and evidence integrity verification.

## 11. Human Finding Review

POST /api/v1/claims/{claim_id}/reviews/preview

Accepts ReviewPreviewRequest.

The response provides the current assessment and
version-bound review context.

Important response fields include:

- version
- action
- claim_id
- line_id
- rule_id
- state
- proposed_state
- correction_id
- evidence_id
- document_sha256
- correction_sha256
- evidence_metadata_sha256
- finding
- correction
- evidence

POST /api/v1/claims/{claim_id}/reviews

Accepts ReviewSubmitRequest.

The submitted review must match the applicable
server-generated assessment version.

Successful submission returns HTTP 201.

The server verifies the current finding, correction
and evidence context.

Human resolution is distinct from final claim approval.

## 12. Human Financial Decisions

POST /api/v1/claims/{claim_id}/decisions/preview

Accepts DecisionPreviewRequest.

Important response fields include:

- version
- action
- claim_id
- participant_id
- required_flags
- finding_states
- resolutions
- security_observations

POST /api/v1/claims/{claim_id}/decisions

Accepts DecisionSubmitRequest.

Successful finalisation returns HTTP 201.

Approval requires verified financial and evidence
integrity prerequisites.

Required security and human-review acknowledgements
must be supplied where applicable.

The server revalidates the decision context before
recording the final human decision.

Finalised claims reject subsequent correction, review
and decision mutations.

## 13. Evidence Integrity Bindings

Human review records preserve fingerprints of the
reviewed correction and replacement evidence metadata.

The approval workflow independently verifies these
bindings against the current retained records.

Relevant fields include:

- reviewed_evidence_id
- reviewed_document_sha256
- reviewed_correction_sha256
- reviewed_evidence_metadata_sha256

Missing or modified integrity bindings prevent approval.

Obtaining a fresh decision preview cannot legitimise
metadata that no longer matches the original human review.

## 14. Reviewer Packet

GET /api/v1/claims/{claim_id}/packet

Query parameter:

| Field | Allowed values | Default |
|---|---|---|
| fmt | html, json | html |

The packet includes original financial information,
findings, correction history, decision history and
security observations.

Audit information is restricted by access policy.

Important readiness fields include:

- baseline_ready
- finalised
- workflow_enabled
- status

Important expense-line fields include:

- original_result
- current_result
- resolved_finding_count
- unresolved_finding_count

The legacy result field preserves the original
validation result.

Original financial amounts are not overwritten by
replacement evidence.

Clients must inspect baseline_ready before interpreting
empty findings or clean line results.

A missing verified baseline does not establish that
a claim is ready for approval.

Finalised status is reconciled with the persisted
human decision and finalisation guard.

Inconsistent decision history returns HTTP 409.

## 15. Browser Workflow Endpoints

The browser workflow router uses the prefix:

    /dashboard/workflow

| Method | Relative path |
|---|---|
| GET | /claims |
| POST | /findings/load |
| GET | /claims/{claim_id}/packet |
| GET | /claims/{claim_id}/evidence/{evidence_id} |
| POST | /claims/{claim_id}/reviews/preview |
| POST | /claims/{claim_id}/reviews |
| POST | /claims/{claim_id}/decisions/preview |
| POST | /claims/{claim_id}/decisions |

These endpoints use authenticated browser sessions.

Protected browser workflow POST requests require exactly
one X-CSRF-Token header containing the session-bound token.

Missing, duplicate or invalid CSRF tokens are rejected
before workflow services are invoked.

Actor identity is derived from the authenticated browser
session, never from the submitted request body.

The browser receives a restricted packet representation
rather than unrestricted internal persistence records.

The browser packet does not expose raw audit events.

## 16. HTTP Error Handling

| Status | Interpretation |
|---|---|
| 200 | Successful retrieval or preview |
| 201 | Successful workflow record creation |
| 400 | Invalid request where applicable |
| 401 | Authentication required |
| 403 | Action or role denied |
| 404 | Unknown or inaccessible claim or resource |
| 409 | Workflow conflict or integrity failure |
| 413 | Upload size restriction where applicable |
| 422 | Request or document validation failure |
| 500 | Internal application failure |
| 503 | Required service or configuration unavailable |

Not every status applies to every endpoint.

Clients must not automatically retry a rejected
financial decision without reviewing its current
workflow context.

A stale preview requires reassessment.

An integrity failure requires reconciliation rather
than bypassing the server's safeguards.

## 17. Safe Integration Example

Use a valid individual credential supplied securely
through the local environment.

The following read-only example retrieves the
synthetic C01 reviewer packet:

    curl --fail-with-body \\
      -H "X-API-Key: $CLAIMFLOW_CLIENT_KEY" \\
      "http://127.0.0.1:8000/api/v1/claims/C01/packet?fmt=json"

CLAIMFLOW_CLIENT_KEY is an example client-side shell
variable, not a declared application configuration key.

Never commit its value.

## 18. Verified Integration Acceptance

Results recorded on 28 November 2026:

| Verification | Result |
|---|---|
| Targeted API regression | 434 passed |
| API regression duration | 29.60 seconds |
| Application route contracts inspected | 26 |
| Extended live HTTP acceptance | 192/192 |
| Final Chromium acceptance | 30/30 |
| Python compilation | Passed |
| JavaScript syntax validation | Passed |

The API regression covers authentication, authorisation,
corrections, replacement evidence, human workflow
operations and packet readiness.

These results describe controlled synthetic acceptance
and do not establish production security certification.

## 19. Known Limitations

- The demonstration uses a predefined synthetic dataset.
- General-purpose claim intake is not established by
  the documented acceptance results.
- Image-only PDF OCR remains outside verified coverage.
- Automatic currency conversion is not implemented.
- Suspicious instruction detection is not comprehensive.
- Production cloud deployment requires separate validation.
- Independent security and scalability assessments remain
  outstanding.

Historical non-finalised reviews without the required
metadata bindings may require reconciliation or a new
authorised human review.

## 20. Related Documentation

- [Project README](../README.md)
- [Architecture](ARCHITECTURE.md)
- [Security and Governance](SECURITY.md)
- [Evaluation Report](EVALUATION_REPORT.md)

## Appendix A. Generated JSON Request Schemas

The following schemas are generated directly from the
implemented Pydantic models.

They include inherited request properties and declared
validation constraints.

### CorrectionRequest

    {
      "additionalProperties": false,
      "description": "Untrusted participant correction request.\n\nActor identity, participant ownership and workflow state\nmust never be supplied by the client.",
      "properties": {
        "line_id": {
          "maxLength": 100,
          "minLength": 1,
          "pattern": "^[A-Za-z0-9][A-Za-z0-9_-]{0,99}$",
          "title": "Line Id",
          "type": "string"
        },
        "rule_id": {
          "enum": [
            "R1",
            "R2",
            "R3"
          ],
          "title": "Rule Id",
          "type": "string"
        },
        "explanation": {
          "maxLength": 2000,
          "minLength": 1,
          "title": "Explanation",
          "type": "string"
        }
      },
      "required": [
        "line_id",
        "rule_id",
        "explanation"
      ],
      "title": "CorrectionRequest",
      "type": "object"
    }

### ReviewPreviewRequest

    {
      "additionalProperties": false,
      "description": "Request a read-only human finding assessment.",
      "properties": {
        "line_id": {
          "maxLength": 100,
          "minLength": 1,
          "pattern": "^[A-Za-z0-9][A-Za-z0-9_-]{0,99}$",
          "title": "Line Id",
          "type": "string"
        },
        "rule_id": {
          "enum": [
            "R1",
            "R2",
            "R3"
          ],
          "title": "Rule Id",
          "type": "string"
        },
        "action": {
          "enum": [
            "resolve",
            "waive",
            "return"
          ],
          "title": "Action",
          "type": "string"
        }
      },
      "required": [
        "line_id",
        "rule_id",
        "action"
      ],
      "title": "ReviewPreviewRequest",
      "type": "object"
    }

### ReviewSubmitRequest

    {
      "additionalProperties": false,
      "description": "Submit a human review bound to a previous assessment.",
      "properties": {
        "line_id": {
          "maxLength": 100,
          "minLength": 1,
          "pattern": "^[A-Za-z0-9][A-Za-z0-9_-]{0,99}$",
          "title": "Line Id",
          "type": "string"
        },
        "rule_id": {
          "enum": [
            "R1",
            "R2",
            "R3"
          ],
          "title": "Rule Id",
          "type": "string"
        },
        "action": {
          "enum": [
            "resolve",
            "waive",
            "return"
          ],
          "title": "Action",
          "type": "string"
        },
        "justification": {
          "maxLength": 2000,
          "minLength": 1,
          "title": "Justification",
          "type": "string"
        },
        "expected_version": {
          "maxLength": 64,
          "minLength": 64,
          "pattern": "^[a-f0-9]{64}$",
          "title": "Expected Version",
          "type": "string"
        }
      },
      "required": [
        "line_id",
        "rule_id",
        "action",
        "justification",
        "expected_version"
      ],
      "title": "ReviewSubmitRequest",
      "type": "object"
    }

### DecisionPreviewRequest

    {
      "additionalProperties": false,
      "description": "Request a read-only final decision assessment.",
      "properties": {
        "action": {
          "enum": [
            "approve",
            "reject"
          ],
          "title": "Action",
          "type": "string"
        }
      },
      "required": [
        "action"
      ],
      "title": "DecisionPreviewRequest",
      "type": "object"
    }

### DecisionSubmitRequest

    {
      "additionalProperties": false,
      "description": "Submit an explicitly authorised final human decision.",
      "properties": {
        "action": {
          "enum": [
            "approve",
            "reject"
          ],
          "title": "Action",
          "type": "string"
        },
        "justification": {
          "maxLength": 2000,
          "minLength": 1,
          "title": "Justification",
          "type": "string"
        },
        "expected_version": {
          "maxLength": 64,
          "minLength": 64,
          "pattern": "^[a-f0-9]{64}$",
          "title": "Expected Version",
          "type": "string"
        },
        "acknowledged_flags": {
          "items": {
            "maxLength": 512,
            "minLength": 1,
            "type": "string"
          },
          "title": "Acknowledged Flags",
          "type": "array"
        }
      },
      "required": [
        "action",
        "justification",
        "expected_version",
        "acknowledged_flags"
      ],
      "title": "DecisionSubmitRequest",
      "type": "object"
    }
