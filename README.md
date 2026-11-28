# ClaimFlow

## AI-Assisted Reimbursement Claim Validation

ClaimFlow is a human-centred financial evidence validation
platform designed to assist workforce development programmes,
nonprofit organisations and financial reviewers with the
assessment of reimbursement claims.

Developed as part of the MentorMeCollective Google Cloud
Launchpad Build Phase.

## Problem Statement

Manual reimbursement processing can result in missing
supporting documents, inconsistent financial amounts,
ineligible expenses, delayed corrections and insufficient
visibility into the reasons behind financial decisions.

ClaimFlow addresses these challenges through deterministic
financial validation, advisory AI-assisted document inspection,
structured correction workflows and accountable human review.

## Core Capabilities

- Deterministic financial validation.
- Missing receipt and invoice detection.
- Financial amount discrepancy detection.
- Expense eligibility period validation.
- AI-assisted receipt inspection.
- International currency-aware receipt validation.
- Suspicious document instruction detection.
- Individual authentication and role-based authorisation.
- Claim ownership enforcement.
- Replacement PDF evidence submission.
- Automated financial rechecking.
- Human finding resolution.
- Version-bound review and decision previews.
- Evidence integrity verification.
- Human-only approval and rejection.
- Finalised workflow protection.
- Persistent audit history.
- Reviewer packet export in JSON and printable HTML.
- Authenticated browser dashboard.

## Human Decision Authority

ClaimFlow is a decision-support system.

AI-generated observations and automated financial checks
are advisory. Neither AI nor the deterministic validation
engine can independently approve or reject a claim.

Final decisions require an authorised human reviewer.

## Programme Rules

The demonstration uses the fictional BrightPath Workforce
Reimbursement Program.

| Rule | Description |
|---|---|
| R1 | Supporting receipt or invoice required |
| R2 | Claimed amount must match receipt total |
| R3 | Receipt date must fall within the eligible period |
| R4 | Claim form and participant information required |
| R5 | Expense category must be eligible |
| R6 | Final decisions require human authority |
| R7 | Instructions embedded in documents are untrusted |

R1-R3 form the automated financial evaluation baseline.
R4 and R5 are programme preconditions and are not represented
as independently evaluated automated MVP findings.

## Technology Stack

| Component | Technology |
|---|---|
| Backend | Python and FastAPI |
| Database | Google Cloud Firestore |
| Frontend | Jinja2, HTML and JavaScript |
| AI | Google Gemini through Google Gen AI SDK |
| PDF processing | pypdf |
| Financial dataset | openpyxl |
| Testing | pytest |
| Browser acceptance | Playwright and Chromium |
| Containerisation | Docker |

## Logical Architecture

    Browser Dashboard / REST API Client
                    |
        Authentication and Authorisation
                    |
             FastAPI Application
                    |
        +-----------+-----------+
        |           |           |
    Financial    Advisory    Correction
      Rules         AI        Services
        |           |           |
        |           |     Human Review
        |           |           |
        |           |     Human Decision
        |           |           |
        +-----------+-----------+
                    |
                Firestore
                    |
             Reviewer Packet
                    |
          JSON / HTML / Dashboard

## Verified MVP Evaluation

Results recorded on 28 November 2026.

| Metric | Result |
|---|---:|
| Synthetic claims | 10 |
| Expense lines | 13 |
| Expected financial findings | 9 |
| Detected financial findings | 9 |
| False positives | 0 |
| False negatives | 0 |
| Deterministic precision | 100% |
| Deterministic recall | 100% |
| Deterministic F1 score | 100% |
| Live HTTP acceptance | 192/192 |
| Final Chromium acceptance | 30/30 |
| Automated test modules | 55 |

These results describe controlled synthetic evaluation.
They do not establish equivalent accuracy or security
across real-world financial documents.

The final complete automated regression passed all 1,780
tests in 42.41 seconds, with zero failures, errors or skips.
The machine-readable JUnit duration was 42.386 seconds.

The final repository inspection covered 85 changed files,
with zero selected credential pattern findings, sensitive
filenames, whitespace findings or unreviewed files.

These results establish local MVP engineering acceptance.
Final container and production deployment verification
remain outstanding.

## Local Development

Create and activate a Python virtual environment:

    python -m venv .venv
    source .venv/bin/activate

Install the required dependencies:

    python -m pip install -r requirements-dev.txt -r requirements-gcp.txt

The application requires the authorised synthetic workbook:

    data/ClaimFlow_Synthetic_Claims.xlsx

Configure an isolated Firestore emulator and individual
development identities before starting the application.

Do not use production credentials for local acceptance.

Start the application:

    python -m uvicorn app.main:app --host 127.0.0.1 --port 8000

Application entry points:

- Health: http://127.0.0.1:8000/health
- Login: http://127.0.0.1:8000/login
- Dashboard: http://127.0.0.1:8000/dashboard

Authenticated routes require valid runtime configuration.

## Automated Testing

    python -m pytest -q
    python -m compileall -q app tests
    node --check app/static/workflow_panel.js

Run tests using isolated development configuration.

## Docker

The Dockerfile uses Python 3.13 and includes the synthetic
workbook from the local build context.

    docker build -t claimflow-mvp:release-candidate .

Runtime credentials must be supplied securely outside the
container image.

Final release image compatibility and deployment are
subject to separate acceptance verification.

## Documentation

- [Architecture](docs/ARCHITECTURE.md)
- [API Integration](docs/API_INTEGRATION.md)
- [Security](docs/SECURITY.md)
- [Evaluation Report](docs/EVALUATION_REPORT.md)
- [Deployment](docs/DEPLOYMENT.md)
- [Demonstration Guide](docs/DEMO_GUIDE.md)
- [Release Acceptance](docs/RELEASE_ACCEPTANCE.md)

## Development Status

ClaimFlow is an MVP release candidate.

Production deployment, real-world evaluation, operational
security assessment and broader document coverage remain
future validation requirements.

## Data Privacy

The demonstration uses synthetic reimbursement records.
Never commit real participant information, financial
documents, access tokens or cloud service credentials.
