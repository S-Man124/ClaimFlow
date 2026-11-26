# ClaimFlow Technical Evaluation Report

**Evaluation date:** 26 November 2026
**Project:** ClaimFlow
**Programme:** Mentor Me Collective Build Phase
**Evaluation environment:** Local development and Docker
**Data classification:** Synthetic demonstration data

## 1. Executive Summary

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

## 2. Evaluation Methodology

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

## 3. Deterministic Financial Validation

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

## 4. Automated Regression Testing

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

## 5. Gemini Model Compatibility

Six Gemini models were evaluated using synthetic evidence.

Four models passed the benchmark.

The selected primary model was gemini-3.5-flash-lite.

Alternative models were included in the bounded recovery
strategy. Alternative-model failover was tested through
simulation, but was not required during the successful
live reliability evaluation.

Model availability may change over time.

## 6. International Receipt Reliability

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

## 7. Integrated Docker Evaluation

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

## 8. Financial and Document Security Safeguards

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

## 9. Runtime Health and Resource Utilisation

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

## 10. Known Limitations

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

## 11. Evidence Integrity and Confidentiality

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

## 12. Conclusion

ClaimFlow demonstrates a working hybrid architecture
combining deterministic rules, AI-assisted evidence
extraction, financial validation, bounded provider
recovery and human-controlled review.

The observed improvements support continued development
towards a reliable, secure and internationally adaptable
reimbursement management platform.

Further evaluation and production security integration
are required before operational deployment.
