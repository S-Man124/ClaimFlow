# ClaimFlow Security and Governance

## 1. Security Objectives

ClaimFlow is designed to preserve financial evidence
integrity, restrict access to authorised identities and
maintain accountable human decision authority.

The system treats uploaded documents, AI output and
client-provided workflow data as untrusted.

## 2. Authentication

ClaimFlow supports individual authenticated identities.

Implemented authentication components include:

- Individual API access credentials.
- Credential digest verification.
- Identity-bound signed browser sessions.
- Session configuration validation.
- CSRF protection for browser workflow mutations.

The legacy development API key does not grant unrestricted
access to protected individual financial workflows.

## 3. Authorisation

The application enforces role-based permissions and
claim ownership through central access-control services.

| Capability | Submitter | Reviewer | Administrator |
|---|---|---|---|
| Access authorised claim data | Scoped | Scoped | Policy-controlled |
| Submit participant correction | Scoped | Policy-controlled | Policy-controlled |
| Resolve financial findings | No | Authorised | No |
| Approve or reject claims | No | Authorised | No |

All actions remain subject to implemented endpoint
policy and trusted runtime identity configuration.

Administrative privileges do not independently grant
human financial decision authority.

## 4. Security Modules

The following modules are located in app/security/.

| Module | Responsibility |
|---|---|
| access_control.py | Central HTTP access guards |
| api_identity.py | Individual API authentication |
| authorisation.py | Role and ownership enforcement |
| browser_session.py | Browser session and CSRF integration |
| claim_ownership.py | Trusted claim ownership |
| credentials.py | Individual credential verification |
| identity.py | Authenticated identity model |
| identity_session.py | Signed identity-bound sessions |
| permissions.py | Role and action permissions |
| workflow_audit.py | Authenticated workflow attribution |

## 5. Document Security

Uploaded documents are processed through validation
and security inspection controls.

Implemented safeguards include:

- PDF upload validation.
- Document processing restrictions.
- Isolated receipt extraction.
- Suspicious embedded instruction detection.
- Evidence integrity verification.
- Restricted evidence retrieval.
- Advisory treatment of extracted document content.

Documents cannot grant themselves additional privileges
or override programme rules.

## 6. AI Safety

AI is an advisory evidence inspection capability.

The application does not delegate final approval or
rejection to an AI model.

AI-generated content must pass application-level
validation before it is used as financial evidence.

Uncertain or suspicious results require appropriate
human attention.

Provider failure must not silently become a successful
financial validation result.

## 7. Financial Evidence Integrity

ClaimFlow preserves original financial evidence and
separates subsequent corrections from baseline records.

Integrity controls include:

- SHA-256 document fingerprints.
- Retained evidence byte verification.
- Financial baseline fingerprints.
- Version-bound review previews.
- Version-bound decision previews.
- Reviewed correction metadata fingerprints.
- Reviewed replacement evidence metadata fingerprints.
- Review and audit record consistency checks.

A new preview cannot legitimise modified evidence that
no longer matches the original human review.

## 8. Human Decision Authority

Only an authorised human reviewer can record final
approval or rejection.

Automated validation and successful replacement receipt
rechecks cannot independently approve a claim.

Final decision prerequisites are evaluated by the server.

Finalisation guards prevent duplicate final decisions
and further mutation of finalised workflows.

## 9. Audit and Accountability

Workflow audit records associate financial actions with
authenticated identities.

The audit history supports traceability of corrections,
human reviews and final decisions.

Audit visibility is restricted according to access policy.

Historical records are preserved rather than rewritten
to conceal original financial discrepancies.

## 10. Browser and API Protection

Implemented protections include:

- Authenticated browser and API access.
- Claim ownership enforcement.
- CSRF verification.
- Restricted browser response fields.
- Private response caching controls.
- Escaped printable packet content.
- Text-based JavaScript DOM rendering.
- Finalised workflow control restrictions.

The server remains the authoritative security boundary.

Disabling a browser control is not a substitute for
server-side authorisation.

## 11. Credential and Repository Hygiene

Do not commit:

- Environment files containing secrets.
- Individual access tokens.
- Browser session signing keys.
- Service account credentials.
- Private runtime configuration.
- Private cryptographic keys.
- Real participant or financial documents.
- Local runtime logs.

Use isolated synthetic projects for development and
acceptance testing.

Supply deployment secrets through approved external
runtime configuration.

## 12. Verified Security Acceptance

The 28 November 2026 live acceptance verified:

- Rejection of unauthorised financial workflow operations.
- Rejection of modified reviewed correction metadata.
- Rejection of modified reviewed evidence metadata.
- Rejection of missing review integrity bindings.
- Rejection of inconsistent audit integrity bindings.
- Rejection of stale final decision versions.
- Rejection of duplicate final decisions.
- Rejection of post-finalisation workflow mutations.
- HTTP 409 for inconsistent finalisation guards.
- Preservation of original retained evidence.
- Preservation of suspicious document observations.

The extended live HTTP suite passed 192 of 192 checks.

The final Chromium presentation suite passed 30 of
30 checks without observed JavaScript errors or workflow
mutation requests.

Ten post-review metadata mutation scenarios were
successfully blocked during live acceptance.

## 13. Threat and Control Summary

| Threat | Implemented control |
|---|---|
| Unauthorised claim access | Identity and ownership checks |
| Privilege escalation | Server-side role enforcement |
| Browser request forgery | CSRF verification |
| Embedded malicious instructions | Document security inspection |
| Evidence substitution | Document fingerprints |
| Post-review metadata modification | Reviewed metadata bindings |
| Stale approval submission | Version-bound decision context |
| Duplicate approval | Finalisation guard |
| Inconsistent decision history | Packet reconciliation |
| Historical evidence concealment | Original evidence preservation |
| Unauthorised audit disclosure | Restricted audit visibility |

These controls reduce risk within the tested application
boundary but do not eliminate all security threats.

## 14. Known Limitations

ClaimFlow is an MVP release candidate.

Local synthetic acceptance does not constitute:

- Independent penetration testing.
- Production security certification.
- Regulatory compliance certification.
- Real-world fraud detection validation.
- Production availability or scalability assurance.

Additional requirements before production use include
cloud IAM review, operational monitoring, credential
rotation, incident response planning, data retention
policies and independent security assessment.

Image-only document OCR, broader real-world receipt
coverage and currency conversion remain limitations.

The final Chromium suite did not independently perform
adversarial DOM injection testing or direct REST API
versus browser response parity testing.

## 15. Historical Workflow Compatibility

Existing finalised historical decisions are preserved.

Non-finalised historical reviews without the required
metadata integrity bindings may require reconciliation
or a new authorised human review before approval.

Historical evidence must not be silently rewritten to
manufacture missing integrity bindings.
