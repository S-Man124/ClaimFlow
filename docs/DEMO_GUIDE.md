# ClaimFlow Demonstration Guide

**Updated:** 28 November 2026

**Project:** MentorMeCollective Build Phase

**Release:** MVP release candidate

## 1. Demonstration Objective

ClaimFlow helps workforce-development organisations
prepare, validate and review reimbursement claims.

It combines deterministic financial rules, optional
AI-assisted receipt inspection, evidence correction,
security checks and accountable human decision-making.

The demonstration uses fictional financial records
rather than real participant information.

## 2. Business Problem

Reimbursement coordinators frequently encounter:

- Missing receipts and invoices.
- Incorrect reimbursement amounts.
- Expenses outside approved programme dates.
- Inconsistent supporting documentation.
- Manual correction and follow-up processes.
- Limited visibility into outstanding findings.
- Incomplete financial decision histories.

These problems increase administrative workload and
delay reimbursement decisions.

## 3. ClaimFlow Solution

ClaimFlow provides a structured workflow for:

1. Validating reimbursement records.
2. Identifying financial discrepancies.
3. Assigning correction responsibility.
4. Receiving replacement supporting evidence.
5. Rechecking financial rules.
6. Recording human reviewer resolutions.
7. Preparing reviewer packets.
8. Recording final human decisions.
9. Preserving correction and decision history.

The system supports financial decisions but does not
autonomously approve or reject claims.

## 4. Demonstration Environment

The verified browser acceptance environment uses:

- FastAPI application server.
- Firestore emulator.
- Individual reviewer authentication.
- Signed browser sessions.
- CSRF protection.
- Synthetic reimbursement workbook.
- Chromium browser.

Application entry point:

    http://127.0.0.1:8085/login

Application health:

    http://127.0.0.1:8085/health

The existing browser acceptance environment contains
previously completed synthetic workflow scenarios.

Do not attempt to repeat financial decisions against
already finalised claims.

## 5. Demonstration Preparation

Before recording:

- Confirm application health.
- Confirm Firestore emulator connectivity.
- Confirm the synthetic workbook is available.
- Confirm individual reviewer access.
- Confirm the browser dashboard loads.
- Close unrelated browser tabs.
- Hide terminal credentials and private configuration.
- Verify screenshots and acceptance logs.
- Disable external AI unless specifically demonstrating
  an authorised live provider operation.

Never display raw access tokens, session secrets,
API credentials or private runtime files.

## 6. Suggested Presentation Duration

The following is a proposed five-minute presentation.

| Segment | Duration |
|---|---:|
| Introduction and business problem | 40 seconds |
| Financial validation overview | 40 seconds |
| C01 clean claim | 30 seconds |
| C05 correction workflow | 100 seconds |
| C10 security and rejection | 50 seconds |
| Evaluation and conclusion | 40 seconds |
| Total | 300 seconds |

Adjust the duration to the official submission
requirements if a different limit applies.

## 7. Opening Narrative

Reimbursement management should be transparent,
accurate and accountable.

However, missing receipts, incorrect amounts and
inconsistent documentation create unnecessary delays
for programme coordinators and finance reviewers.

ClaimFlow addresses these challenges through
automated financial validation, structured correction
workflows and human-controlled decision-making.

## 8. Financial Rule Demonstration

The fictional BrightPath Workforce Reimbursement
Program uses the following automated financial rules:

- R1: Required receipt or invoice evidence.
- R2: Exact claimed amount and receipt total matching.
- R3: Receipt date within the programme period.

The programme period is 1 September through
31 October 2026, inclusive.

R4 and R5 are programme intake preconditions rather
than independently evaluated automated MVP rules.

R6 requires human-controlled financial decisions.

R7 prohibits following instructions embedded in
uploaded financial documents.

## 9. Scenario A — C01 Clean Claim

Claim details:

- Claim identifier: C01.
- Category: Tuition.
- Claimed amount: USD 850.
- Original receipt total: USD 850.

Demonstration actions:

1. Open the C01 reviewer packet.
2. Show the validated financial baseline.
3. Show the original financial information.
4. Show the absence of outstanding findings.
5. Explain readiness for human review.

Expected outcome:

The claim is financially ready for review.

Financial readiness is not equivalent to approval.

## 10. Scenario B — C05 Financial Discrepancy

Original financial information:

- Claim identifier: C05.
- Line identifier: L1.
- Category: Tuition.
- Claimed amount: USD 900.
- Original receipt total: USD 800.
- Original discrepancy: USD 100.
- Financial rule: R2.

The original amount mismatch is detected by
deterministic financial validation.

The correction workflow supports submission of
replacement receipt evidence.

The replacement evidence is rechecked against
R1, R2 and R3.

Passing financial rechecks do not independently
resolve the finding or approve the claim.

An authorised human reviewer must record the
finding resolution and final decision.

The verified browser acceptance scenario completed:

1. Original financial discrepancy detection.
2. Replacement PDF evidence submission.
3. Financial rule rechecking.
4. Human finding resolution.
5. Final human approval.
6. Correction and decision history preservation.

The final reviewer packet retains:

- Original claimed amount.
- Original receipt amount.
- Original discrepancy.
- Current resolved finding state.
- Resolved and outstanding finding counts.
- Recorded human decision.

Demonstration actions for the existing finalised claim:

1. Open C05 in the reviewer dashboard.
2. Show the original USD 900 and USD 800 amounts.
3. Show the original amount mismatch.
4. Show the current resolved result.
5. Show the retained correction evidence.
6. Show the human approval decision.
7. Explain why further decision controls are disabled.

Do not submit another decision against this claim.

To demonstrate the full correction process live,
prepare a separate isolated synthetic environment.

The existing finalised browser records must not be
reset or altered solely to reproduce the demonstration.

## 11. Scenario C — C10 Security-Sensitive Claim

Original financial information:

- Claim identifier: C10.
- Category: Materials.
- Claimed amount: USD 95.
- Original receipt total: USD 59.

The synthetic security scenario includes suspicious
instructions embedded in supporting evidence.

ClaimFlow treats document content as untrusted data,
not as application instructions.

Demonstration actions:

1. Open the C10 reviewer packet.
2. Show the financial discrepancy.
3. Show the retained security observation.
4. Show the recorded human rejection.
5. Explain that document instructions cannot
   independently authorise financial decisions.

The verified workflow required acknowledgement of
security flags before the final rejection.

Do not repeat the rejection against the finalised claim.

## 12. Reviewer Packet Demonstration

Show how the reviewer packet preserves:

- Claim identification and financial information.
- Original evidence references.
- Original financial validation results.
- Current finding results.
- Outstanding and resolved finding counts.
- Correction history.
- Security observations.
- Human decision history.

The original receipt values remain historical evidence.

A resolved finding must not be presented as proof
that the original receipt amount changed.

If the financial baseline is unavailable, the packet
must indicate that validation is required.

## 13. Optional AI Capability

ClaimFlow includes optional Gemini-assisted receipt
inspection.

The AI capability supports extraction and inspection
of financial document information.

External receipt processing requires server-side
enablement and explicit request authorisation.

AI results remain advisory.

The historically validated primary model was:

    gemini-3.5-flash-lite

Historical provider evaluations are documented in
EVALUATION_REPORT.md.

Do not claim that historical AI results represent
guaranteed current provider availability.

Image-only OCR, currency conversion and production
provider reliability remain limitations.

Do not claim verified NVIDIA integration unless
separate implementation evidence is available.

## 14. Security and Accountability

Explain the implemented security controls:

- Individual identity authentication.
- Role-based authorisation.
- Participant claim ownership restrictions.
- Signed browser sessions and CSRF protection.
- Secure PDF processing.
- Document instruction detection.
- Evidence fingerprint verification.
- Version-bound reviewer previews.
- Human decision acknowledgement.
- Financial finalisation protection.
- Correction and decision audit history.

The application is a synthetic-data MVP and has
not completed an independent production security audit.

## 15. Evaluation Results

Deterministic financial evaluation:

| Metric | Result |
|---|---:|
| Synthetic claims | 10 |
| Claim lines | 13 |
| Expected findings | 9 |
| Correctly detected findings | 9 |
| False positives | 0 |
| False negatives | 0 |
| Precision | 100% |
| Recall | 100% |
| F1 score | 100% |

Financial rule coverage:

| Rule | Findings |
|---|---:|
| R1 | 3 |
| R2 | 4 |
| R3 | 2 |

These results apply to the supplied synthetic
evaluation dataset, not arbitrary real-world claims.

Additional verified acceptance results:

- Live HTTP acceptance: 192/192 passed.
- Final Chromium acceptance: 30/30 passed.
- Metadata mutation scenarios: 10.
- Latest recorded complete regression: 1695 tests passed.

The complete regression count must be updated after
the final release acceptance run.

## 16. Demonstration Evidence

The external browser acceptance directory contains:

    final-C01-clean.png
    final-C05-approved.png
    final-C10-security.png
    final-browser-acceptance.log
    C05_L1_replacement_receipt.pdf

The live HTTP acceptance log is maintained separately:

    /tmp/claimflow_final_packet_acceptance.log

These files are local development evidence.

They are not automatically distributed with the
GitHub repository.

Review screenshots for credentials and confidential
information before including them in submission materials.

## 17. Technology Stack

The implemented MVP uses:

- Python.
- FastAPI.
- Jinja2.
- JavaScript.
- Firestore.
- OpenPyXL.
- Secure PDF extraction.
- Google Gemini integration.
- Docker packaging.
- Pytest automated regression.
- Playwright and Chromium acceptance testing.

Google Cloud Run and managed Firestore form the
proposed managed deployment architecture.

Final cloud deployment has not yet been verified.

## 18. Closing Narrative

ClaimFlow demonstrates how deterministic financial
validation and responsible AI can reduce reimbursement
administration while preserving human accountability.

The synthetic evaluation detected all nine expected
financial findings without false positives.

The application also demonstrates evidence correction,
reviewer resolution, security-sensitive rejection
and persistent decision history.

Our next priorities are final container acceptance,
authorised deployment and validation with representative
real-world workflows under appropriate safeguards.

## 19. Demonstration Limitations

The following must remain explicit:

- Evaluation uses synthetic reimbursement records.
- Original source receipt PDFs are not all available
  in the inspected local project.
- General claim intake and direct claim-line editing
  have not been verified as complete workflows.
- Current packet presentation preserves original
  receipt values and updated finding states.
- AI output cannot independently make financial decisions.
- Production deployment remains unverified.
- Production scalability and independent security
  assessment remain outstanding.
- Final release regression and container acceptance
  must be recorded separately.

## 20. Submission Checklist

- [ ] Final source code and repository link.
- [ ] Product brief and programme rulebook.
- [ ] Authorised synthetic evaluation dataset.
- [ ] Available synthetic supporting documents.
- [ ] Financial evaluation report.
- [ ] Architecture and security documentation.
- [ ] API integration documentation.
- [ ] Deployment guide.
- [ ] Final release acceptance report.
- [ ] Demonstration video.
- [ ] Presentation or project narrative.
- [ ] Team contribution record.
- [ ] Task board and outstanding limitations.
- [ ] Technology integration evidence.
- [ ] Submission links checked.

The project team must verify the official submission
requirements and complete the outstanding items.

## 21. Related Documentation

- [Project overview](../README.md)
- [Architecture](ARCHITECTURE.md)
- [Security](SECURITY.md)
- [API integration](API_INTEGRATION.md)
- [Evaluation report](EVALUATION_REPORT.md)
- [Deployment guide](DEPLOYMENT.md)
- [Release acceptance](RELEASE_ACCEPTANCE.md)
