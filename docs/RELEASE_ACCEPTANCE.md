# ClaimFlow Release Acceptance Report

**Updated:** 28 November 2026

**Project:** MentorMeCollective Build Phase

**Release classification:** Synthetic-data MVP

**Release status:** Local engineering acceptance passed; release packaging pending

## 1. Purpose

This document defines the acceptance criteria and
records the verified engineering evidence supporting
the ClaimFlow MVP release candidate.

It distinguishes completed development validation
from pending release and production verification.

## 2. Product Scope

ClaimFlow supports reimbursement validation and
human-controlled financial decision-making through:

- Deterministic financial rule evaluation.
- Financial discrepancy identification.
- Correction ownership and tracking.
- Replacement receipt evidence submission.
- Financial rule rechecking.
- Human reviewer finding resolution.
- Reviewer packet generation.
- Human approval and rejection.
- Correction and decision audit history.
- Optional AI-assisted receipt inspection.

The application does not autonomously approve
or reject reimbursement claims.

## 3. Release Acceptance Principles

The release must satisfy the following principles:

1. Financial results must be reproducible.
2. Original financial evidence must be preserved.
3. Missing evidence must not establish readiness.
4. Unauthorised users must not make decisions.
5. External AI output must remain advisory.
6. Suspicious document instructions must remain untrusted.
7. Finalised financial decisions must be protected.
8. Private credentials must remain outside Git.
9. Deployment claims must reflect verified evidence.
10. Outstanding limitations must remain explicit.

## 4. Deterministic Financial Evaluation

The evaluation uses the supplied fictional BrightPath
Workforce Reimbursement Program dataset.

| Metric | Verified result |
|---|---:|
| Synthetic claims | 10 |
| Claim lines | 13 |
| Receipt records | 10 |
| Expected findings | 9 |
| True positives | 9 |
| False positives | 0 |
| False negatives | 0 |
| Precision | 100% |
| Recall | 100% |
| F1 score | 100% |

Financial rule distribution:

| Rule | Expected findings |
|---|---:|
| R1 - Missing evidence | 3 |
| R2 - Amount mismatch | 4 |
| R3 - Date outside programme period | 2 |

The results apply only to the supplied synthetic dataset.

They do not establish general financial validation
accuracy across real-world reimbursement documents.

## 5. Synthetic Dataset Integrity

Required workbook:

    data/ClaimFlow_Synthetic_Claims.xlsx

Verified SHA-256:

    3767eef26d0da747d537fc8ccf8c031926d178134b5c62694e6e607ac971c51a

The original workbook remains unchanged.

Repository distribution authorisation remains pending.

The workbook must be obtained through an authorised
team distribution channel before building the application.

## 6. Automated Regression Evidence

Previously recorded complete regression:

- Passed: 1695 tests.
- Duration: 38.39 seconds.

Subsequent targeted regression:

- API and authorisation regression: 434 passed.
- Financial answer-key regression: 3 passed.
- Packet and readiness regression: 60 passed.

These targeted results overlap with other test suites
and must not be added together to calculate a unique
automated regression total.

### Final complete regression

Status: PASSED

- Evaluation date: 28 November 2026.
- Tests executed: 1780.
- Tests passed: 1780.
- Failures: 0.
- Errors: 0.
- Skipped: 0.
- Pass rate: 100%.
- Terminal duration: 42.41 seconds.
- JUnit duration: 42.386 seconds.
- Python version: 3.14.4.
- pytest version: 9.2.0.

The final regression followed newline-only corrections
to app/packet.py and app/storage.py. Parsed Python logic
was verified unchanged before the complete rerun.

## 7. Live HTTP Acceptance

| Acceptance area | Result |
|---|---|
| Total live HTTP checks | 192/192 passed |
| Metadata mutation scenarios | 10 |
| Valid correction workflow | Passed |
| Human finding resolution | Passed |
| Final human approval | Passed |
| Final human rejection | Passed |
| Duplicate finalisation protection | Passed |
| Baseline readiness protection | Passed |
| Finalised packet reconciliation | Passed |

The HTTP acceptance environment used an isolated
Firestore emulator project.

External AI and production cloud credentials were
disabled during deterministic acceptance testing.

## 8. Browser Acceptance

Final Chromium acceptance:

    30/30 PASSED

Verified representative scenarios:

- C01: Clean financial claim.
- C05: Corrected and human-approved claim.
- C10: Security-sensitive and human-rejected claim.

The final browser acceptance was read-only apart
from authentication.

No financial mutation requests or JavaScript errors
were reported during that acceptance run.

The existing finalised demonstration records must
remain protected against duplicate decisions.

## 9. Financial Evidence Integrity

The verified correction and decision workflow binds
human reviewer decisions to the relevant correction
and replacement evidence metadata.

The acceptance scenarios verified rejection of
missing or modified integrity bindings.

Stale reviewer previews cannot independently
authorise final financial decisions.

The original receipt values remain visible in
reviewer packets after finding resolution.

The current finding state is presented separately
from the original financial result.

## 10. Authentication and Authorisation

The MVP implements:

- Individual access credentials.
- Server-controlled identity configuration.
- Role-based authorisation.
- Participant claim ownership restrictions.
- Signed browser sessions.
- CSRF protection.
- Reviewer-only financial decisions.

Administrative access does not independently grant
financial approval or rejection permissions.

The current authentication mechanism is an MVP
implementation rather than enterprise identity
infrastructure.

## 11. AI Acceptance and Limitations

ClaimFlow includes optional Gemini-assisted receipt
inspection.

Historical AI evaluations are documented separately
in EVALUATION_REPORT.md.

External processing requires server-side enablement
and explicit request authorisation.

AI results remain advisory.

The deterministic financial evaluation metrics must
not be presented as AI model accuracy metrics.

Current provider availability, production reliability,
image-only OCR and currency conversion remain
limitations.

Verified NVIDIA integration has not been established.

## 12. Repository Security Acceptance

Previously completed repository inspections included:

- Tracked and untracked source review.
- Selected credential-pattern inspection.
- Sensitive filename inspection.
- Git exclusion validation.
- Docker exclusion configuration review.
- Whitespace validation.

The public environment template contains no
working credentials.

A final inspection must cover every release change,
including documentation and newly created files.

Automated pattern checks do not replace manual
security review.

## 13. Documentation Acceptance

Required primary documentation:

- README.md
- docs/ARCHITECTURE.md
- docs/SECURITY.md
- docs/API_INTEGRATION.md
- docs/EVALUATION_REPORT.md
- docs/DEPLOYMENT.md
- docs/DEMO_GUIDE.md
- docs/RELEASE_ACCEPTANCE.md

Supporting artifacts:

- .env.example
- docs/evaluation/final_mvp_evaluation.json

The machine-readable evaluation records the verified
final regression and repository inspection results.

## 14. Final Container Acceptance

Status: PENDING

Required verification:

- Build a new release candidate image.
- Verify the Python 3.13 container runtime.
- Verify the synthetic workbook fingerprint.
- Verify private file exclusions.
- Start an isolated container.
- Confirm application and storage health.
- Confirm individual authentication.
- Confirm representative financial workflows.
- Record the final image identifier.

Historical Docker evaluations are not substitutes
for testing the current release candidate.

## 15. Managed Cloud Deployment

Status: NOT VERIFIED

Google Cloud Run and managed Firestore remain
the proposed managed deployment architecture.

Production deployment requires authorised cloud
configuration, service identities, runtime secrets,
access restrictions and independent acceptance.

Local emulator health does not establish managed
cloud deployment readiness.

## 16. Release Acceptance Gates

| Gate | Acceptance status |
|---|---|
| Deterministic financial evaluation | Passed |
| Live HTTP acceptance | Passed |
| Final Chromium acceptance | Passed |
| Metadata integrity acceptance | Passed |
| Documentation creation | Passed: 8 primary documents |
| Final complete regression | Passed: 1780/1780 |
| Final source and secret inspection | Passed: 85/85 changed files |
| Dataset distribution authorisation | Pending |
| Git staging and commit | Pending |
| GitHub synchronisation | Pending |
| Final Docker acceptance | Pending |
| Managed cloud deployment | Not verified |
| Demonstration video | Pending |
| Team submission | Pending |

## 17. Feature Freeze Policy

The final complete regression and source inspection
have passed. The MVP enters feature freeze after the
updated release manifest is verified.

During feature freeze, changes should be limited to:

- Release-blocking defect corrections.
- Security defect corrections.
- Deployment compatibility corrections.
- Documentation accuracy corrections.
- Submission packaging.

Any application source change after final acceptance
requires appropriate regression verification.

Do not introduce unrelated functionality solely
to expand the submission feature list.

## 18. Known Limitations

The current MVP has the following limitations:

- Synthetic financial evaluation dataset.
- Original source receipt PDFs are not all available.
- General claim intake is not fully verified.
- Direct claim-line editing is not fully verified.
- Current packets preserve original receipt amounts.
- No autonomous financial approval or rejection.
- Image-only OCR limitations.
- No verified currency conversion workflow.
- No verified managed cloud deployment.
- No independent production security assessment.
- No production scalability or load certification.
- No verified operational disaster recovery process.

These limitations must remain visible in technical
and submission materials.

## 19. Final Release Evidence

The following information must be recorded before
declaring the applicable release gates complete:

| Evidence | Recorded value |
|---|---|
| Final automated regression count | 1780/1780 passed |
| Final regression duration | 42.41s terminal; 42.386s JUnit |
| Final source inspection | 85/85 inspected; zero selected-pattern findings |
| Git commit identifier | Pending |
| GitHub repository synchronisation | Pending |
| Release Docker image identifier | Pending |
| Container runtime acceptance | Pending |
| Managed cloud deployment | Not verified |

## 20. Release Conclusion

ClaimFlow has demonstrated deterministic financial
validation, evidence correction, human reviewer
resolution, security-sensitive rejection and
persistent decision history in synthetic acceptance
environments.

The MVP remains a release candidate until the
remaining applicable release gates are completed.

Production readiness must not be inferred from
synthetic acceptance results alone.
