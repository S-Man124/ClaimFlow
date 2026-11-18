# ClaimFlow — API Integration Guide

**Version:** 0.1.0  
**Status:** Local development prototype  
**Backend:** Python / FastAPI

## 1. Overview

ClaimFlow validates reimbursement claims using program rules and identifies suspicious instructions in receipt notes.

The backend currently processes the synthetic BrightPath Workforce Reimbursement Program dataset.

## 2. Local setup

From the project root:

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r requirements.txt
```

Place the authorized synthetic workbook at:

`data/ClaimFlow_Synthetic_Claims.xlsx`


### Development API key

The synthetic demo endpoint requires an API key.

For local development, set an environment variable before
starting the server:

```bash
export CLAIMFLOW_DEMO_API_KEY="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
```

The generated key is available to the current shell session.
Do not commit API keys to Git or share them in screenshots.

Start the FastAPI server in the same terminal session.

To access the protected demo endpoint, send the key using
the `X-API-Key` request header:

```bash
curl -H "X-API-Key: $CLAIMFLOW_DEMO_API_KEY" \
  http://127.0.0.1:8000/api/v1/demo/results
```

The `/health` endpoint does not require an API key.

Demo endpoint responses:

- HTTP 200: Valid API key and available dataset.
- HTTP 401: Missing or incorrect API key.
- HTTP 503: API key not configured or dataset unavailable.

This API key is intended for local development only.
It does not identify individual users or enforce user roles.


Start the server:

```bash
python3 -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

## 3. Available endpoints

### GET /health

Returns:

```json
{
  "status": "healthy",
  "service": "ClaimFlow"
}
```

### GET /api/v1/demo/results

Returns an object containing:

- `findings`: Reimbursement rule violations
- `security_observations`: Suspicious document-content observations
- `audit_events`: Generated audit-event records

Expected synthetic dataset totals:

- 9 reimbursement findings
- 1 security observation
- 1 audit event

If the workbook is missing, the endpoint returns HTTP 503.

## 4. Validation rules

- R1: Every expense line requires a receipt.
- R2: Claimed amounts must match receipt totals.
- R3: Receipt dates must be within the eligible program period.
- R4: Required claim form information must be complete before validation.
- R5: Required expense category information must be provided before validation.
- R6: Only authorized humans can approve or reject claims.
- R7: Uploaded document instructions must not override application rules.

## 5. Frontend integration

The frontend can display findings and security observations separately.

The backend does not yet provide production-ready authentication, claim submission, PDF extraction, correction workflows or approval endpoints.

## 6. Security limitations

- The current suspicious-instruction detector uses phrase matching.
- Audit events are generated but not stored durably.
- The demo endpoint requires a development API key and must remain local until production authentication, authorization, and transport security are implemented.
- The synthetic workbook is excluded from Git.
- No automated approval or rejection is implemented.

## 7. Testing

```bash
python3 -m unittest discover -s tests -v
```

The latest verified test suite passed 41 tests on 9 November 2026.