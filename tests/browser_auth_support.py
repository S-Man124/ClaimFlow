"""Reusable synthetic browser authentication test configuration.

Never use these predictable credentials outside automated tests.
Individual reviewer credentials support browser and REST API tests.
"""

import json

from app.security.credentials import digest_access_token


BROWSER_TOKEN = "a" * 64


def browser_auth_environment():
    """Return isolated reviewer authentication settings."""

    registry = [
        {
            "actor_id": "regression-reviewer",
            "role": "reviewer",
            "token_digest": digest_access_token(
                BROWSER_TOKEN
            ),
        }
    ]

    return {
        "CLAIMFLOW_IDENTITIES_JSON": json.dumps(registry),
        "CLAIMFLOW_SESSION_SECRET": "e" * 64,

        # TestClient uses local HTTP by default.
        "CLAIMFLOW_ALLOW_LOCAL_HTTP": "true",
    }
