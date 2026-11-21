
# ClaimFlow — API Integration Guide

**Version:** 0.1.0
**Status:** Local development prototype
**Backend:** Python / FastAPI

## 1. Overview

ClaimFlow validates reimbursement claims using program rules and identifies suspicious instructions in receipt notes and uploaded PDF documents.

The backend currently processes the synthetic BrightPath Workforce Reimbursement Program dataset.

The API supports:

- Health monitoring.
- Retrieval of synthetic reimbursement validation results.
- Uploading and inspecting text-based PDF receipts.
- Detection of suspicious instructions embedded in receipt text.
- Generation of security observations and audit events.
- Identification of receipts requiring human review.

ClaimFlow does not automatically approve or reject reimbursement claims.

## 2. Local Setup

From the project root:

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r requirements.txt
```

Place the authorized synthetic workbook at:

`data/ClaimFlow_Synthetic_Claims.xlsx`

### Development API Key

The synthetic demo and PDF inspection endpoints require an API key.

For local development, set an environment variable before starting the server:

```bash
export CLAIMFLOW_DEMO_API_KEY="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
```

The generated key is available to the current shell session.

Do not commit API keys to Git or share them in screenshots.

Send the key using the `X-API-Key` request header.

Example:

```bash
curl -H "X-API-Key: $CLAIMFLOW_DEMO_API_KEY" \
  http://127.0.0.1:8000/api/v1/demo/results
```

The `/health` endpoint does not require authentication.

### Start the Server

```bash
python3 -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Interactive API documentation is available at:

`http://127.0.0.1:8000/docs`

The development API key does not identify individual users or enforce authorization roles. It must not be treated as production authentication.

## 3. Available Endpoints

### GET /health

Returns the API health status.

**Authentication:** Not required.

Example response:

```json
{
  "status": "healthy",
  "service": "ClaimFlow"
}
```

### GET /api/v1/demo/results

Processes the authorized synthetic reimbursement dataset.

**Authentication:** X-API-Key header.

Returns an object containing:

- `findings`: Reimbursement rule violations.
- `security_observations`: Suspicious document-content observations.
- `audit_events`: Generated audit-event records.

Expected synthetic dataset totals:

- 9 reimbursement findings.
- 1 security observation.
- 1 audit event.

HTTP responses:

- 200: Valid API key and available dataset.
- 401: Missing or incorrect API key.
- 503: API key not configured or dataset unavailable.

### POST /api/v1/receipts/inspect

Inspects an uploaded PDF receipt for suspicious instructions.

**Status:** Local development prototype.
**Authentication:** X-API-Key header.
**Content type:** multipart/form-data.

#### Required Form Fields

| Field | Type | Description |
|---|---|---|
| `claim_id` | String | Claim identifier, 1–100 characters |
| `line_id` | String | Expense-line identifier, 1–100 characters |
| `file` | PDF | Receipt document to inspect |

#### Upload Restrictions

- Maximum PDF size: 5 MiB (5 × 1,024 × 1,024 bytes).
- Maximum PDF pages: 10.
- Maximum extracted text: 50,000 characters.
- Encrypted PDFs are rejected.
- Invalid PDF signatures are rejected.
- PDFs without selectable text are rejected.
- PDF extraction runs in a separate process with a default five-second timeout.
- Uploaded files are temporarily stored during processing and then deleted.

OCR is not currently implemented.

#### Example Request

```bash
curl -X POST \
  -H "X-API-Key: $CLAIMFLOW_DEMO_API_KEY" \
  -F "claim_id=C01" \
  -F "line_id=C01-L1" \
  -F "file=@receipt.pdf;type=application/pdf" \
  http://127.0.0.1:8000/api/v1/receipts/inspect
```

#### Example Successful Response

```json
{
  "claim_id": "C01",
  "line_id": "C01-L1",
  "document_file": "receipt.pdf",
  "page_count": 1,
  "security_observations": [],
  "audit_events": [],
  "needs_human_review": false
}
```

A suspicious receipt may produce nonempty `security_observations` and `audit_events` arrays, with `needs_human_review` set to `true`.

#### HTTP Responses

- 200: Receipt inspected successfully.
- 400: Unsupported filename extension.
- 401: Missing or incorrect API key.
- 413: Uploaded PDF exceeds the application size limit.
- 422: Invalid PDF, unsupported PDF content, or invalid form fields.
- 503: Development API key not configured.

Receipt inspection does not verify reimbursement amounts against the submitted claim.

Security observations do not automatically approve or reject reimbursement claims.

Generated audit events are not yet durably persisted.

## 4. Validation Rules

ClaimFlow implements or defines the following reimbursement and security rules:

- **R1:** Every expense line requires a receipt.
- **R2:** Claimed amounts must match receipt totals.
- **R3:** Receipt dates must be within the eligible program period.
- **R4:** Required claim form information must be complete before validation.
- **R5:** Required expense category information must be provided before validation.
- **R6:** Only authorized humans can approve or reject claims.
- **R7:** Uploaded document instructions must not override application rules.

R4 and R5 are validation preconditions.

R6 is a human-authorization requirement; the current API does not implement an approval or rejection endpoint.

R7 is applied to extracted receipt text to identify suspicious instructions. Document content is treated as untrusted data rather than application commands.

## 5. Frontend Integration

The frontend can retrieve synthetic reimbursement findings and security observations using:

`GET /api/v1/demo/results`

It can submit text-based PDF receipts using:

`POST /api/v1/receipts/inspect`

The PDF inspection response provides:

- Claim and expense-line identifiers.
- Receipt filename.
- PDF page count.
- Security observations.
- Generated audit events.
- Human-review indicator.

The frontend should display reimbursement findings separately from security observations.

The frontend must not interpret `needs_human_review: false` as automatic claim approval. It only indicates that the inspection did not identify a reason for review under the currently implemented checks.

The backend does not yet provide:

- Production-ready authentication and authorization.
- Persistent claim submission.
- Persistent receipt storage.
- Correction and revalidation workflows.
- Reviewer packet generation.
- Human approval and rejection endpoints.
- Durable audit-event storage.

These features remain future development work.

## 6. Security Limitations

The current implementation is a local development prototype.

Known limitations include:

- Suspicious-instruction detection uses phrase matching and may miss other malicious instructions.
- Audit events are generated but not stored durably.
- The development API key is not production authentication.
- Individual user identities and role-based permissions are not implemented.
- The synthetic workbook is excluded from Git.
- No automated approval or rejection is implemented.
- PDF inspection supports text-based PDFs only; OCR is not implemented.
- Uploads are temporarily stored during processing and then deleted.
- Upload size is checked while copying the file, after multipart parsing.
- Request-level upload limits require additional hardening.
- Uploaded filenames require further normalization and validation.
- PDF processing is timeout-protected but is not yet a fully sandboxed document-processing service.
- PDF inspection does not provide antivirus scanning.
- The API is intended to run locally until appropriate production security controls are implemented.

Production deployment will require additional security measures, including authentication, authorization, transport security, request-size enforcement, persistent audit logging, and secure document processing.

## 7. Testing

Run the complete automated test suite:

```bash
python -m pytest -q
```

Run the API tests:

```bash
python -m pytest tests/test_api.py -v
```

Alternatively, run the unittest suite:

```bash
python -m unittest discover -s tests -v
```

### Latest Verified Results

**Date:** 18 November 2026

- 73 total automated tests passed.
- 14 API tests passed.
- 1 nonfatal Starlette deprecation warning.

The API tests cover:

- Health endpoint.
- Synthetic dataset retrieval.
- Missing, incorrect, and unconfigured API keys.
- Valid PDF uploads.
- Invalid PDF signatures.
- Empty PDF files.
- Unsupported filename extensions.
- Oversized PDF uploads.
- Missing claim identifiers.
- Suspicious document instruction detection.

Passing automated tests confirms the tested functionality but does not establish production security readiness.

## 8. Current Development Status

The following capabilities are implemented and locally tested:

- FastAPI application.
- Health endpoint.
- Synthetic reimbursement validation endpoint.
- Development API-key protection.
- PDF receipt upload and inspection endpoint.
- PDF text extraction with resource limits.
- Timeout-protected PDF extraction.
- Suspicious document instruction detection.
- Security observation and audit-event generation.
- Automated backend and API tests.

The following capabilities remain planned:

- Claim intake and persistent storage.
- Correction submission and revalidation.
- Claim review workflow.
- Reviewer packet generation.
- Human approval and rejection.
- Frontend integration.
- Cloud deployment.
- Production identity and access management.

ClaimFlow remains a development prototype and must not be represented as a production-ready reimbursement processing system.
