# ClaimFlow Deployment Guide

**Updated:** 28 November 2026

**Release status:** MVP release candidate

## 1. Purpose

This document describes the local development environment,
container build requirements, runtime configuration and
proposed Google Cloud deployment architecture.

ClaimFlow is a reimbursement decision-support application.
Financial approval and rejection remain human-controlled.

Production deployment has not yet been verified.

## 2. Runtime Architecture

ClaimFlow uses:

- FastAPI for application and REST API execution.
- Uvicorn as the ASGI application server.
- Jinja2 and JavaScript for browser presentation.
- Firestore for persistent financial workflow records.
- OpenPyXL for synthetic workbook processing.
- Optional Gemini-assisted receipt inspection.
- Docker for container packaging.

The local development environment uses Python 3.14.4.
The Dockerfile uses Python 3.13-slim.

The final container must be tested independently of the
local Python environment.

## 3. Verified Development Prerequisites

| Component | Observed configuration |
|---|---|
| Operating environment | Ubuntu under WSL |
| Local Python | 3.14.4 |
| Docker Engine | 29.1.3 |
| Firestore emulator | 127.0.0.1:8080 |
| Acceptance application | 127.0.0.1:8085 |
| Container listening port | 8080 |

Docker Engine access and local emulator connectivity
were verified on 28 November 2026.

Google Cloud CLI was not installed in the inspected
development environment.

## 4. Repository Setup

Obtain the authorised ClaimFlow repository and navigate
to its root directory.

Create a Python virtual environment:

    python -m venv .venv
    source .venv/bin/activate

Install the application and development dependencies:

    python -m pip install -r requirements.txt
    python -m pip install -r requirements-gcp.txt
    python -m pip install -r requirements-dev.txt

Dependency versions are defined in the repository
requirements files.

## 5. Synthetic Dataset Requirement

The application requires the following workbook:

    data/ClaimFlow_Synthetic_Claims.xlsx

The original workbook contains four visible worksheets:

| Worksheet | Records after header |
|---|---:|
| Claim_Lines | 13 |
| Receipts | 10 |
| Answer_Key | 9 |
| Notes | 3 |

The workbook represents fictional reimbursement claims.

Expected SHA-256 fingerprint:

    3767eef26d0da747d537fc8ccf8c031926d178134b5c62694e6e607ac971c51a

Verify the workbook before building the application:

    sha256sum data/ClaimFlow_Synthetic_Claims.xlsx

The workbook is currently excluded from Git.

Until authorised repository distribution is established,
developers must obtain the original synthetic workbook
through an approved team distribution channel.

A fresh repository clone alone is therefore insufficient
to build the application.

Do not substitute real participant or financial records.

## 6. Runtime Environment Configuration

The public .env.example file documents the application
configuration contract.

It intentionally contains no working credentials.

| Variable | Purpose |
|---|---|
| GOOGLE_CLOUD_PROJECT | Firestore project |
| FIRESTORE_EMULATOR_HOST | Local emulator address |
| CLAIMFLOW_IDENTITIES_JSON | Individual identity registry |
| CLAIMFLOW_SESSION_SECRET | Session signing secret |
| CLAIMFLOW_ALLOW_LOCAL_HTTP | Local HTTP cookie exception |
| CLAIMFLOW_AI_RECEIPT_ENABLED | External receipt AI enablement |
| GEMINI_API_KEY | Optional Gemini authentication |
| GEMINI_MODEL | AI model selection |
| CLAIMFLOW_DEMO_API_KEY | Legacy development configuration |
| PORT | Container listening port |

The runtime must receive these values through its process
environment or an explicitly loaded private configuration.

The public template is not automatically a working
authentication configuration.

## 7. Individual Authentication

Individual access tokens must contain exactly 64 lowercase
hexadecimal characters generated from 256 random bits.

Use the application credential generation and digest
functions in app/security/credentials.py.

The identity registry is a non-empty JSON array.

Each record requires:

- actor_id
- role
- token_digest

The participant_id field is supported subject to identity
and role validation requirements.

The registry stores SHA-256 credential digests rather
than raw access tokens.

Duplicate actors, duplicate digests, unexpected fields
and invalid records are rejected.

Supported roles include submitter, reviewer and admin.

Only authorised reviewers may perform financial approval
and rejection.

The registry must remain server-controlled.

Distribute individual raw tokens privately to their
intended users.

## 8. Session Security

CLAIMFLOW_SESSION_SECRET requires an independent random
256-bit value represented by 64 lowercase hexadecimal
characters.

The signing secret must not be reused as an individual
access token or legacy development key.

Browser sessions expire after 1800 seconds.

Session contents are signed rather than encrypted.

Do not place confidential financial information or raw
credentials inside session payloads.

Secure cookies are enabled by default.

CLAIMFLOW_ALLOW_LOCAL_HTTP=true is permitted only for
isolated local HTTP development.

Production execution must use HTTPS and retain secure
cookie behaviour.

## 9. Local Firestore Emulator

Start the Firestore emulator using the team's existing
local emulator configuration.

Verify that it is reachable before starting ClaimFlow.

For local execution, configure:

    GOOGLE_CLOUD_PROJECT=claimflow-local
    FIRESTORE_EMULATOR_HOST=127.0.0.1:8080

Use a dedicated synthetic project identifier for each
isolated acceptance environment.

Do not use production project identifiers for local
mutation tests.

The Firestore client is initialised lazily and reused
within the application process.

## 10. Local Application Execution

Prepare a private runtime environment containing valid
individual identity configuration and an independent
session signing secret.

For local browser testing, explicitly enable the local
HTTP cookie exception.

Start the application from the repository root:

    python -m uvicorn app.main:app --host 127.0.0.1 --port 8085

Use a different available port if the existing acceptance
server is already running.

Verify application health:

    curl --fail http://127.0.0.1:8085/health

Browser entry point:

    http://127.0.0.1:8085/login

API documentation:

    http://127.0.0.1:8085/docs

A healthy storage connection does not establish that
authentication or financial workflows are configured
correctly. Verify those separately.

## 11. Optional AI Processing

External receipt processing is disabled by default.

The following conditions must both be satisfied:

1. Server-side AI processing is explicitly enabled.
2. The individual request explicitly authorises processing.

A valid Gemini credential and available model are also
required for live provider execution.

The historically validated primary model was:

    gemini-3.5-flash-lite

Provider availability and pricing may change.

Do not enable external processing for confidential
documents without appropriate authorisation.

AI output is advisory and cannot independently approve
or reject financial claims.

## 12. Docker Image Build

The Dockerfile installs application and Google Cloud
dependencies and copies the application source and
required synthetic workbook.

Build a separate release candidate image:

    docker build -t claimflow-mvp:release-candidate .

Do not overwrite historical evaluation image tags.

The build requires the original synthetic workbook.

The Docker build context excludes private environment
files, credentials, local logs and unrelated datasets.

Never pass private credentials through Docker build
arguments or bake them into image layers.

## 13. Local Container Execution

Container runtime configuration must be supplied
separately from the image.

For Linux or WSL host-network execution, an isolated
local test can use host networking and an available
application port such as 8086.

Example planned runtime command:

    docker run --rm --name claimflow-release-test \
        --network host \
        --env-file /absolute/private/runtime.env \
        -e PORT=8086 \
        claimflow-mvp:release-candidate

The private runtime file must exist, contain valid
configuration and have restricted filesystem permissions.

For this host-network example, configure the emulator
address as 127.0.0.1:8080.

Use a new synthetic Firestore project identifier.

Disable external AI for deterministic release acceptance.

The host-network example is intended for the inspected
Linux development environment. It is not a portable
networking configuration for every Docker platform.

Verify the application using:

    curl --fail http://127.0.0.1:8086/health

The final release image and this runtime configuration
remain subject to container acceptance testing.

## 14. Docker Permission Troubleshooting

The Docker daemon socket normally requires root access
or authorised Docker group membership.

Inspect the current groups:

    id

Inspect the Docker service:

    sudo service docker status

Verify engine connectivity:

    docker info --format 'Server version: {{.ServerVersion}}'

Docker group membership grants effectively root-level
host access. Restrict membership to trusted developers.

Never weaken Docker socket permissions to 666 or 777.

In the inspected WSL environment, the missing newgrp
utility was provided by util-linux-extra.

A new group-enabled shell restored Docker access without
restarting the running emulator or application.

## 15. Proposed Google Cloud Deployment

The proposed managed deployment architecture consists of:

- Artifact Registry for container image distribution.
- Cloud Run for application execution.
- Managed Firestore for persistent storage.
- Secret Manager for sensitive runtime configuration.
- A dedicated least-privilege service identity.
- HTTPS and restricted service access.
- Operational monitoring and audit controls.

Before deployment:

1. Establish an authorised Google Cloud project.
2. Confirm billing, quotas and required APIs.
3. Configure the managed Firestore database.
4. Configure a restricted runtime service identity.
5. Provision runtime secrets outside the image.
6. Verify the release container locally.
7. Publish the verified image to an authorised registry.
8. Deploy with explicit service access restrictions.
9. Perform authenticated cloud acceptance testing.

Remove FIRESTORE_EMULATOR_HOST entirely when targeting
managed Firestore.

Set GOOGLE_CLOUD_PROJECT explicitly to the authorised
cloud project.

Use application default credentials through the managed
service identity rather than embedded service-account keys.

Retain secure cookies and disable local HTTP exceptions.

External AI should remain disabled unless separately
authorised and configured.

These are proposed deployment requirements, not evidence
of completed cloud infrastructure provisioning.

## 16. Release Acceptance Requirements

Before declaring a release candidate ready:

- Complete the full automated regression suite.
- Validate Python and JavaScript syntax.
- Inspect tracked and untracked source files.
- Verify repository and container credential exclusions.
- Verify the synthetic workbook fingerprint.
- Build the final Docker image.
- Confirm application health inside the container.
- Confirm authenticated access and role restrictions.
- Confirm representative financial workflow behaviour.
- Confirm finalised decision protection.
- Record the image identifier and acceptance results.

Do not claim production readiness from a local health
check or historical container evaluation alone.

## 17. Operational Limitations

The current application is a synthetic-data MVP.

The following remain outstanding:

- Authorised reproducible workbook distribution.
- Final release container acceptance.
- Managed cloud deployment verification.
- Production identity infrastructure.
- Independent security assessment.
- Production scalability and load testing.
- Operational backup and disaster recovery validation.

The current identity registry is an MVP authentication
mechanism, not a complete enterprise identity platform.

## 18. Related Documentation

- [Project overview](../README.md)
- [Architecture](ARCHITECTURE.md)
- [Security](SECURITY.md)
- [API integration](API_INTEGRATION.md)
- [Evaluation report](EVALUATION_REPORT.md)
- [Demonstration guide](DEMO_GUIDE.md)
- [Release acceptance](RELEASE_ACCEPTANCE.md)
