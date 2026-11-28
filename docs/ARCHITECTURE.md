# ClaimFlow System Architecture

## 1. Architecture Overview

ClaimFlow implements a modular FastAPI application with
Firestore persistence, server-rendered browser templates
and JavaScript workflow presentation.

Financial validation, AI inspection, evidence processing,
human review and final decision services have separate
responsibilities.

## 2. Logical Component Architecture

    Browser Dashboard       REST API Client
            |                     |
            +----------+----------+
                       |
         Authentication and Authorisation
                       |
              FastAPI Application
                       |
       +---------------+---------------+
       |               |               |
    Financial      Advisory        Correction
     Baseline         AI            Service
       |               |               |
       |          AI Evidence      Replacement
       |           Inspection       Evidence
       |                               |
       |                        Financial Recheck
       |                               |
       |                         Human Review
       |                               |
       |                         Human Decision
       |                               |
       +---------------+---------------+
                       |
                   Firestore
                       |
              Reviewer Packet
                       |
          +------------+------------+
          |            |            |
      Dashboard       JSON     Printable HTML

## 3. Application Entry Points

| Module | Responsibility |
|---|---|
| app/main.py | FastAPI application and dashboard entry points |
| app/findings_api.py | Findings, corrections, evidence and packets |
| app/workflow_api.py | Human review and decision endpoints |
| app/browser_workflow.py | Authenticated browser workflow |
| app/storage.py | Firestore persistence support |

## 4. Deterministic Financial Validation

| Module | Responsibility |
|---|---|
| app/claimflow_rules.py | R1-R3 financial validation |
| app/baseline_inventory.py | Baseline inventory |
| app/baseline_integrity.py | Baseline integrity and fingerprints |
| app/baseline_service.py | Persistent baseline management |

The original financial dataset is preserved throughout
the correction and human decision workflow.

The financial baseline evaluates:

- R1: Required supporting receipt or invoice.
- R2: Exact financial amount agreement.
- R3: Eligible expense period.

The demonstration programme uses an inclusive eligibility
period from 1 September to 31 October 2026.

## 5. AI and Receipt Inspection

AI-assisted receipt inspection provides advisory
document analysis and evidence extraction.

The application validates extracted financial information
and treats uploaded document instructions as untrusted.

AI output does not independently establish financial
approval, rejection or finding resolution.

The deterministic rules engine remains separate from
the advisory AI capability.

## 6. Correction and Evidence Services

| Module | Responsibility |
|---|---|
| app/correction_context.py | Correction context validation |
| app/correction_service.py | Correction lifecycle |
| app/correction_recheck.py | Deterministic evidence recheck |
| app/evidence_correction_service.py | Replacement evidence submission |
| app/evidence_binary.py | Binary evidence handling |
| app/local_receipt_evidence.py | Local receipt evidence processing |
| app/replacement_receipt.py | Replacement receipt validation |
| app/retained_evidence.py | Retained evidence integrity |

A successful automated recheck does not independently
resolve a financial finding.

Human review is required before the finding is resolved.

## 7. Human Review and Decision Services

| Module | Responsibility |
|---|---|
| app/review_context.py | Version-bound review context |
| app/reviewer_service.py | Human finding resolution |
| app/decision_context.py | Decision preview context |
| app/decision_evidence.py | Reviewed evidence integrity |
| app/decision_history.py | Review and audit consistency |
| app/decision_validation.py | Final decision prerequisites |
| app/decision_service.py | Human decision finalisation |

Final approval is bound to the reviewed correction and
replacement evidence metadata.

Missing or modified integrity bindings prevent approval.

Finalised workflows reject subsequent correction,
review and decision operations.

## 8. Finding Lifecycle

    open
      |
      | Correction submitted
      v
    correction_submitted
      |
      +---- Human return ------> open
      |
      +---- Human resolution --> resolved

Finding resolution and final claim approval are separate
operations.

Automated rechecking cannot independently move a finding
into its resolved state.

## 9. Claim Readiness and Finalisation

    Claim packet requested
              |
       Verified baseline?
          /         \
        No           Yes
        |             |
    Baseline      Outstanding
    required       findings?
                   /       \
                 Yes        No
                  |          |
                Needs      Ready for
              correction     review
                  |          |
                  +----+-----+
                       |
              Authorised human
              decision process
                       |
                 +-----+-----+
                 |           |
              Approved    Rejected
                 |           |
                 +-----+-----+
                       |
               Finalised and locked

Approval is subject to all financial, security and
evidence integrity prerequisites.

The shared packet readiness service reconciles persisted
final decisions with their finalisation guards.

Inconsistent decision history returns HTTP 409 rather
than presenting an unverified final status.

## 10. Firestore Persistence

| Collection | Responsibility |
|---|---|
| claim_baselines | Verified financial baselines |
| findings | Financial findings |
| corrections | Submitted correction records |
| replacement_evidence | Replacement evidence metadata |
| finding_reviews | Human finding review records |
| decisions | Final human decisions |
| claim_workflows | Finalisation guards |
| audit_events | Attributed workflow history |

Retained replacement evidence also includes associated
binary chunks.

Security observations are maintained separately from
the deterministic financial finding count.

## 11. Reviewer Packet

The reviewer packet is constructed by app/packet.py.

Readiness and finalisation reconciliation are implemented
in app/packet_readiness.py.

The packet distinguishes:

- Original financial amounts and document references.
- Original validation findings.
- Current finding resolution status.
- Resolved and outstanding finding counts.
- Correction history.
- Human decision history.
- Security observations.
- Authorised audit information.

Original financial discrepancies remain visible even
after successful human resolution.

The original receipt amount is not overwritten with
the replacement receipt amount.

## 12. Browser Presentation

| File | Responsibility |
|---|---|
| app/templates/login.html | Authentication interface |
| app/templates/dashboard.html | Main dashboard |
| app/templates/workflow_panel.html | Financial workflow interface |
| app/static/workflow_panel.js | Dynamic workflow presentation |

The browser receives a restricted packet representation
rather than unrestricted internal persistence records.

The expense table presents eleven columns, including
original and current validation results and separate
resolved and outstanding finding counts.

## 13. Deployment Architecture

The current Dockerfile packages the application and
synthetic financial workbook using Python 3.13.

Firestore provides the persistence layer.

The local acceptance environment uses the Firestore
emulator and isolated synthetic projects.

Production cloud configuration and final container
acceptance remain separate release requirements.

## 14. Architecture Acceptance

As of 28 November 2026:

- Live HTTP acceptance: 192 of 192 checks passed.
- Final Chromium acceptance: 30 of 30 checks passed.
- Deterministic financial findings: 9 of 9 detected.
- Original financial evidence preserved.
- Human decision authority preserved.
- Finalisation guard reconciliation verified.

These results apply to controlled synthetic acceptance
and do not constitute production certification.
