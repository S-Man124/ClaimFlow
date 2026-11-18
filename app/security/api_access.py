
"""Development-only API key verification."""

import os
import secrets

from fastapi import HTTPException, Security
from fastapi.security import APIKeyHeader


api_key_header = APIKeyHeader(
    name="X-API-Key",
    auto_error=False,
)


def require_demo_api_key(
    supplied_key: str | None = Security(api_key_header),
) -> None:
    """Protect the synthetic demo endpoint with a configured key."""

    expected_key = os.getenv("CLAIMFLOW_DEMO_API_KEY")

    if not expected_key:
        raise HTTPException(
            status_code=503,
            detail="Demo API access is not configured",
        )

    if not supplied_key or not secrets.compare_digest(
        supplied_key, expected_key
    ):
        raise HTTPException(
            status_code=401,
            detail="Invalid or missing API key",
            headers={"WWW-Authenticate": "APIKey"},
        )
