# ClaimFlow Technical Evaluation Report

**Updated:** 28 November 2026

**Programme:** MentorMeCollective Google Cloud Launchpad

**Release status:** MVP release candidate

**Data classification:** Synthetic demonstration data

## 1. Executive Summary

ClaimFlow combines deterministic financial validation,
advisory AI-assisted receipt inspection, secure evidence
handling, structured corrections and accountable human
financial decisions.

The current MVP demonstrates:

- Exact agreement with the synthetic financial answer key.
- International currency-aware receipt inspection.
- Recovery from observed external AI provider failures.
- Individual authentication and role-based authorisation.
- Claim ownership enforcement.
- Replacement PDF evidence retention.
- Human-controlled finding resolution.
- Version-bound financial decision assessment.
- Evidence metadata integrity verification.
- Finalised workflow protection.
- Persistent workflow audit history.
- Authenticated reviewer packet presentation.

The system remains a decision-support platform.

Neither AI nor deterministic financial validation can
independently approve or reject reimbursement claims.

## 2. Evaluation Methodology

The evaluation combines separate forms of evidence:

1. Deterministic workbook comparison against an answer key.
2. Automated application and security regression testing.
3. Historical live Gemini model compatibility testing.
4. Historical international receipt reliability testing.
5. Historical integrated Docker evaluation.
6. Live HTTP workflow acceptance using Firestore emulator.
7. Real Chromium browser acceptance.
8. Evidence fingerprint and repository integrity checks.

These experiments have different objectives and sample
sizes. Their results must not be combined into a single
production accuracy or security measurement.

## 3. Synthetic Financial Dataset

The fictional BrightPath Workforce Reimbursement Program
provides the controlled financial evaluation dataset.

| Metric | Result |
|---|---:|
| Claims | 10 |
| Expense lines | 13 |
| Receipt records | 10 |
| Expected financial findings | 9 |
| Clean claims | 2 |
| Claims containing financial findings | 8 |

The evaluation workbook contains Claim_Lines, Receipts
and Answer_Key worksheets.

The deterministic financial rules evaluate required
supporting evidence, exact amount agreement and eligible
receipt dates.

## 4. Deterministic Financial Accuracy

| Rule | Expected | Detected |
|---|---:|---:|
| R1 - Missing supporting evidence | 3 | 3 |
| R2 - Amount discrepancy | 4 | 4 |
| R3 - Ineligible receipt date | 2 | 2 |
| Total | 9 | 9 |

| Metric | Result |
|---|---:|
| True positives | 9 |
| False positives | 0 |
| False negatives | 0 |
| Precision | 100% |
| Recall | 100% |
| F1 score | 100% |

The automated answer-key comparison uses claim identity,
line identity, rule identity and error type.

Both clean claims, C01 and C02, produced no financial
findings.

Human review flags matched the expected answer key.

R7 suspicious document observations are separate from
the financial finding count.

These measurements describe deterministic validation of
structured synthetic records. They are not measurements
of general AI extraction accuracy.

## 5. Automated Engineering Regression

| Verification | Passed | Duration |
|---|---:|---:|
| Historical integrated regression, 26 November | 356 | 22.63s |
| Previous complete regression | 1695 | 38.39s |
| Latest targeted API regression | 434 | 29.60s |
| Latest financial answer-key regression | 3 | 0.97s |
| Latest packet and readiness regression | 60 | 2.38s |
| Final complete regression, 28 November | 1780 | 42.41s |

All listed runs completed without reported test failures.

The suites overlap. Their test counts must not be added
to calculate a total number of unique tests.

The final complete regression was executed on
28 November 2026 using Python 3.14.4 and pytest 9.2.0.

| Final regression metric | Result |
|---|---:|
| Tests executed | 1780 |
| Tests passed | 1780 |
| Failures | 0 |
| Errors | 0 |
| Skipped | 0 |
| Pass rate | 100% |
| Terminal duration | 42.41 seconds |
| JUnit duration | 42.386 seconds |

The final run followed two newline-only source corrections.
Python AST comparisons confirmed unchanged parsed logic.

### Final repository inspection

| Inspection metric | Result |
|---|---:|
| Changed files inspected | 85 |
| Selected credential pattern findings | 0 |
| Sensitive release filenames | 0 |
| Tracked sensitive filenames | 0 |
| Whitespace findings | 0 |
| Unreviewed files | 0 |

The inspection was a selected-pattern and filename check,
not an independent security assessment. External acceptance
evidence was fingerprinted and retained outside Git.

## 6. Historical AI Model Compatibility

Evaluation date: 26 November 2026.

Six Gemini models were evaluated using synthetic evidence.

Four models passed the benchmark.

The selected primary model was gemini-3.5-flash-lite.

Alternative-model recovery was tested through simulation.
Live alternative-model failover was not demonstrated.

Provider model availability may change.

## 7. Historical AI Reliability Improvement

| Metric | Initial | Improved |
|---|---:|---:|
| Synthetic receipts | 5 | 5 |
| Verified receipts | 2 | 5 |
| Verification rate | 40% | 100% |

The observed improvement was 60 percentage points,
equivalent to a 150% relative increase.

The improved experiment recorded eight provider attempts,
three HTTP 503 failures and three successful recoveries.

Average processing time was 3.13 seconds.

These results demonstrate recovery in the tested cases,
not elimination of external provider failures.

## 8. Historical International Currency Evaluation

The integrated Docker evaluation used the
claimflow-mvp:ai-integrated image and Firestore emulator.

| Currency | Verified amount | Decimal places | AI latency |
|---|---:|---:|---:|
| ZAR | 250.00 | 2 | 4.13s |
| JPY | 4500 | 0 | 1.56s |
| KWD | 12.375 | 3 | 1.49s |
| USD | 75.50 | 2 | 2.33s |
| GBP | 120.50 | 2 | 4.42s |

All five clean synthetic receipts were verified.

Across six AI-enabled browser operations, including a
suspicious receipt:

- Provider responses: 6/6.
- Verified clean receipts: 5/5.
- Provider attempts: 6.
- Retries: 0.
- Total AI processing time: 16.02 seconds.
- Average AI processing time: 2.67 seconds.

Original currencies were preserved without conversion.

The suspicious receipt required human review.

The historical measurements were manually recorded from
browser observations, screenshots and terminal output.

See [Historical Docker evaluation](evaluation/integrated_docker_evaluation.json).

## 9. Current Live HTTP Acceptance

Evaluation date: 28 November 2026.

| Metric | Result |
|---|---:|
| Acceptance checks | 192 |
| Passed | 192 |
| Failed | 0 |

The acceptance suite exercised authenticated financial
workflows against an isolated Firestore emulator project.

Verified scenarios included:

- Individual authentication and role enforcement.
- Claim ownership restrictions.
- Financial baseline initialisation.
- Replacement PDF evidence submission.
- Advisory financial rechecking.
- Human finding resolution.
- Version-bound review and decision submissions.
- Post-review metadata integrity enforcement.
- Required security acknowledgements.
- Human approval and rejection.
- Duplicate finalisation protection.
- Original evidence preservation.
- Reviewer packet readiness and final decision status.
- Inconsistent finalisation record rejection.

The suite used synthetic data and did not establish
production cloud deployment or operational security.

## 10. Evidence Integrity Acceptance

The final approval workflow verifies the retained PDF
fingerprint and the metadata fingerprints bound to the
original human review.

Ten post-resolution metadata mutation scenarios were
tested during the live workflow acceptance.

The tested mutations were rejected without creating
unauthorised final decisions or finalisation guards.

Obtaining a fresh decision preview did not legitimise
modified correction or evidence metadata.

After restoring the original records, the authorised
human approval succeeded.

These checks establish the tested integrity behaviour,
not resistance to every possible infrastructure attack.

## 11. Reviewer Packet Evaluation

The reviewer packet distinguishes original financial
evidence from current finding resolution.

Verified presentation includes:

- Original claimed and receipt amounts.
- Original financial discrepancy.
- Current finding result.
- Resolved and outstanding finding counts.
- Correction and decision history.
- Security observations.
- Verified baseline readiness.
- Reconciled final human decision status.

A missing baseline must not be interpreted as evidence
that a claim is ready for approval.

Inconsistent finalisation records return a controlled
HTTP 409 reconciliation error.

## 12. Real Chromium Acceptance

Evaluation date: 28 November 2026.

| Metric | Result |
|---|---:|
| Acceptance checks | 30 |
| Passed | 30 |
| Failed | 0 |
| Browser JavaScript errors | 0 |
| Workflow mutation requests | 0 |
| Screenshots captured | 3 |

The final browser acceptance was read-only with respect
to financial workflow records.

### C01 - Clean claim

The verified financial baseline contained no findings.
The browser displayed the clean expense-line results.

### C05 - Corrected claim

The original claimed amount of USD 900 and original
receipt amount of USD 800 remained visible.

The original amount discrepancy was preserved alongside
the current resolved finding state.

The final authorised human approval was displayed.

Finalised decision controls were unavailable.

### C10 - Security-sensitive claim

The suspicious document observations remained visible.

The final authorised human rejection was preserved.

## 13. Historical Runtime Resource Measurements

The historical Docker runtime snapshot recorded:

| Metric | Result |
|---|---:|
| Container uptime | 43 minutes |
| Application health | Healthy |
| Firestore connectivity | OK |
| CPU utilisation | 0.64% |
| Memory usage | 103.4 MiB |
| Memory utilisation | 2.69% |
| Process/thread count | 17 |

These measurements were a single historical snapshot.

They do not establish release-image performance,
production capacity or availability guarantees.

## 14. Current Limitations

- Evaluation uses a small synthetic financial dataset.
- General-purpose claim intake is not established.
- The complete original synthetic PDF collection has
  not been verified in the current repository inventory.
- Image-only PDF OCR remains outside verified coverage.
- Currency conversion is not implemented.
- Currency-aware receipt inspection is not a complete
  multicurrency accounting workflow.
- Suspicious instruction detection is not comprehensive.
- Live alternative-model failover remains unverified.
- Historical non-finalised reviews without required
  integrity bindings may require reconciliation.
- Production cloud deployment remains unverified.
- Independent security, scalability and load testing
  remain outstanding.
- Final release-image acceptance remains pending.

The current application includes authenticated role
enforcement and persistent financial workflow audit
records. These do not constitute production identity
infrastructure or comprehensive receipt inspection
audit coverage.

## 15. Evaluation Evidence Integrity

Historical evaluation evidence and current acceptance
artifacts are verified using SHA-256 fingerprints.

Raw provider responses, private runtime configuration,
credentials and unsanitised logs remain outside Git.

The original evaluation report is preserved in Appendix A
for historical traceability.

## 16. Conclusion

ClaimFlow demonstrates a functioning hybrid financial
validation architecture combining deterministic rules,
advisory AI, secure correction workflows and accountable
human financial decisions.

Controlled synthetic acceptance supports continued
development and demonstration of the MVP.

Production deployment requires additional operational,
security and real-world financial validation.


---

## Appendix A. Historical Evaluation Report

The following report records the 26 November 2026
evaluation. Its measurements and limitations describe
the earlier implementation and must not be interpreted
as the current release status.

### ClaimFlow Technical Evaluation Report

**Evaluation date:** 26 November 2026
**Project:** ClaimFlow
**Programme:** Mentor Me Collective Build Phase
**Evaluation environment:** Local development and Docker
**Data classification:** Synthetic demonstration data

#### 1. Executive Summary

ClaimFlow combines deterministic financial validation,
AI-assisted receipt evidence extraction, document security
inspection and human-controlled reimbursement review.

The integrated MVP demonstrated:

- 356 passing automated regression tests.
- 100% precision, recall and F1 on the synthetic rule baseline.
- Five verified international receipt currencies.
- Recovery from three actual HTTP 503 provider failures.
- Detection of suspicious instructions embedded in receipts.
- Explicit authorisation before external AI processing.
- Healthy Docker runtime and Firestore emulator connectivity.

These results demonstrate MVP functionality on a limited
synthetic evaluation dataset, not production-wide accuracy.

#### 2. Evaluation Methodology

Evaluation was conducted through separate experiments:

1. Deterministic workbook validation against an answer key.
2. Automated application and security regression tests.
3. Live Gemini financial analysis and model benchmarking.
4. International receipt extraction before reliability recovery.
5. International receipt extraction after reliability recovery.
6. Dedicated financial and security safeguard evaluation.
7. Integrated Docker browser acceptance testing.
8. Runtime health and resource monitoring.

Historical reports were preserved outside the repository.
Ten original reports contained nine unique JSON files
after removing one byte-identical duplicate.

The nine unique reports contain 45 evaluation records.
These records are not 45 independent claims or requests.

#### 3. Deterministic Financial Validation

The final synthetic evaluation workbook contained:

| Metric | Result |
|---|---:|
| Claims | 10 |
| Expense lines | 13 |
| Receipt records | 10 |
| Expected financial findings | 9 |
| Actual financial findings | 9 |
| True positives | 9 |
| False positives | 0 |
| False negatives | 0 |
| Precision | 100% |
| Recall | 100% |
| F1 score | 100% |

The evaluated deterministic rules covered missing receipts,
amount discrepancies and receipt dates outside the
eligible programme period.

Both clean claims, C01 and C02, produced no financial findings.

Human review flags matched the expected answer key
for all nine findings.

The suspicious document observation was evaluated separately
from the nine financial findings.

These metrics represent deterministic validation of structured
synthetic data and must not be presented as AI accuracy.

#### 4. Automated Regression Testing

The latest integrated application regression run produced:

| Metric | Result |
|---|---:|
| Tests executed | 356 |
| Tests passed | 356 |
| Tests failed | 0 |
| Pass rate | 100% |
| Execution time | 22.63 seconds |

Coverage includes financial validation, receipt extraction,
currency precision, AI reliability, endpoint authorisation,
security safeguards and dashboard evidence presentation.

The automated suite was executed in the local Python
development environment. Separate Docker smoke tests
and browser acceptance tests were also completed.

The test pass rate is not a production accuracy measurement.

#### 5. Gemini Model Compatibility

Six Gemini models were evaluated using synthetic evidence.

Four models passed the benchmark.

The selected primary model was gemini-3.5-flash-lite.

Alternative models were included in the bounded recovery
strategy. Alternative-model failover was tested through
simulation, but was not required during the successful
live reliability evaluation.

Model availability may change over time.

#### 6. International Receipt Reliability

The same five synthetic international receipts were used
to evaluate extraction before and after reliability recovery.

| Metric | Initial | Improved |
|---|---:|---:|
| Receipts evaluated | 5 | 5 |
| Verified receipts | 2 | 5 |
| Verification rate | 40% | 100% |

The observed absolute improvement was 60 percentage points.
The relative improvement was 150%.

The improved evaluation recorded:

- Five receipt operations.
- Eight provider attempts.
- Three HTTP 503 failures.
- Three retries and three recovered operations.
- Zero alternative-model failovers.
- Five safely handled receipt operations.
- Average processing time of 3.13 seconds.

The reliability implementation uses bounded retries,
backoff, request timeouts, alternative-model support
and structured processing telemetry.

These observations demonstrate recovery in the tested
cases, not elimination of external provider failures.

#### 7. Integrated Docker Evaluation

The integrated application was built and executed using
the claimflow-mvp:ai-integrated Docker image.

Firestore connectivity was provided by a local emulator.

Five clean synthetic receipts were verified through
the browser-based AI inspection workflow.

| Currency | Verified amount | Decimal places | AI latency |
|---|---:|---:|---:|
| ZAR | 250.00 | 2 | 4.13s |
| JPY | 4500 | 0 | 1.56s |
| KWD | 12.375 | 3 | 1.49s |
| USD | 75.50 | 2 | 2.33s |
| GBP | 120.50 | 2 | 4.42s |

All five receipts contained the date 20 October 2026.

All five were verified on the first provider attempt.
Original currencies were preserved without conversion.

An additional suspicious receipt produced a provider
response but required human review.

Across the six AI-enabled browser operations:

- Provider responses received: 6/6.
- Clean receipts verified: 5/5.
- Provider attempts: 6.
- Retries: 0.
- Total AI processing time: 16.02 seconds.
- Average AI processing time: 2.67 seconds.

Provider response success does not independently establish
receipt evidence validity or reimbursement eligibility.

The integrated results were manually transcribed from
browser observations, screenshots and terminal outputs.

See [Integrated Docker evaluation](evaluation/integrated_docker_evaluation.json).

#### 8. Financial and Document Security Safeguards

Two dedicated financial safeguard cases were evaluated.

Both financial checks and both safeguard checks passed.

The evaluation included uncertain receipt evidence and
suspicious instructions embedded in synthetic documents.

Local and AI-enabled suspicious receipt inspection
both detected the tested suspicious instructions.

The AI-enabled suspicious receipt contained an ambiguous
currency symbol and lacked a verified receipt date.

The system:

- Flagged the document for human review.
- Did not treat uncertain evidence as verified.
- Preserved the suspicious document warning.
- Displayed an R7 security observation.
- Generated a SUSPICIOUS_DOCUMENT_DETECTED inspection event.
- Preserved human authority over reimbursement decisions.

External AI processing is disabled by default and requires
server configuration and explicit per-request authorisation.

The AI service provides advisory evidence only.
It does not independently approve or reject claims.

These tests do not establish universal prompt injection
immunity or complete production security.

#### 9. Runtime Health and Resource Utilisation

A single Docker runtime snapshot recorded:

| Metric | Result |
|---|---|
| Container uptime | 43 minutes |
| Application health | Healthy |
| Firestore connectivity | OK |
| CPU utilisation | 0.64% |
| Memory usage | 103.4 MiB |
| Memory utilisation | 2.69% |
| Process/thread count | 17 |

These observations establish local runtime health
at the time of measurement.

They do not constitute a load test, stress test,
availability guarantee or production capacity assessment.

#### 10. Known Limitations

- Evaluation used small synthetic datasets.
- Browser evaluation results were manually recorded.
- Image-only receipts require additional OCR capabilities.
- Receipt extraction supports selectable PDF text.
- Currency-aware extraction is not a complete multicurrency
  reimbursement or accounting workflow.
- Exchange-rate conversion is not implemented.
- Production role-based endpoint enforcement is pending.
- Persistent receipt inspection audit storage is pending.
- Complete correction and reviewer workflows require
  further integration.
- Live alternative-model failover has not been demonstrated.
- Production deployment and load testing remain outstanding.
- The local Firestore emulator is not production storage.

#### 11. Evidence Integrity and Confidentiality

Historical evaluation reports were deduplicated and
verified using SHA-256 fingerprints.

Nine unique reports passed independent checksum validation.

The protected evidence directory uses permission mode 700.
Preserved reports and manifests use permission mode 600.

Raw historical provider responses remain outside Git
pending full confidentiality review.

The repository contains sanitised evaluation summaries.
Credentials, runtime logs and local environment
configuration must not be committed.

#### 12. Conclusion

ClaimFlow demonstrates a working hybrid architecture
combining deterministic rules, AI-assisted evidence
extraction, financial validation, bounded provider
recovery and human-controlled review.

The observed improvements support continued development
towards a reliable, secure and internationally adaptable
reimbursement management platform.

Further evaluation and production security integration
are required before operational deployment.
