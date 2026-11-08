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
- R6: Only authorized humans can approve or reject claims.
- R7: Uploaded document instructions must not override application rules.

## 5. Frontend integration

The frontend can display findings and security observations separately.

The backend does not yet provide production-ready authentication, claim submission, PDF extraction, correction workflows or approval endpoints.

## 6. Security limitations

- The current suspicious-instruction detector uses phrase matching.
- Audit events are generated but not stored durably.
- The demo endpoint must remain local or otherwise protected.
- The synthetic workbook is excluded from Git.
- No automated approval or rejection is implemented.

## 7. Testing

```bash
python3 -m unittest discover -s tests -v
```

The latest verified test suite passed 21 tests.