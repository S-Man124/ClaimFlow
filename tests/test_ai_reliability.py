"""Permanent automated tests for ClaimFlow AI reliability.

All external Gemini requests are simulated.
No API credentials or network access are required.
"""

from types import SimpleNamespace
from unittest.mock import Mock, patch

import httpx
import pytest

from google.genai import errors, types

from app.ai_reliability import (
    ReliabilityPolicy,
    ReliabilityBudgetExceeded,
    build_model_sequence,
    build_http_options,
    calculate_backoff,
    generate_with_recovery,
    is_retryable_error,
)

from app.ai_telemetry import ReliabilityTelemetry


PRIMARY = "gemini-3.5-flash-lite"
SECONDARY = "gemini-3.1-flash-lite"
TERTIARY = "gemini-3.6-flash"

RESPONSE = SimpleNamespace(
    text='{"test": "success"}'
)


def service_error(code):
    """Create a simulated Gemini API error."""

    return errors.APIError(
        code,
        {"error": {"message": "Synthetic failure"}},
    )


def make_client(outcomes):
    """Create an isolated Gemini client."""

    generate = Mock(side_effect=outcomes)

    client = SimpleNamespace(
        models=SimpleNamespace(
            generate_content=generate,
        ),
    )

    return client, generate


@pytest.fixture(autouse=True)
def disable_real_backoff():
    """Prevent retry delays during automated tests."""

    with patch("app.ai_reliability.time.sleep") as sleep:
        yield sleep


def execute(client, **kwargs):
    """Execute the shared recovery engine."""

    return generate_with_recovery(
        client,
        primary_model=PRIMARY,
        contents="Synthetic test evidence",
        config=types.GenerateContentConfig(
            temperature=0,
        ),
        **kwargs,
    )


# =====================================================
# RETRY CONFIGURATION
# =====================================================


@pytest.mark.parametrize(
    "code",
    [408, 429, 500, 502, 503, 504],
)
def test_transient_http_errors_are_retryable(code):

    assert is_retryable_error(
        service_error(code)
    ) is True


@pytest.mark.parametrize(
    "code",
    [400, 401, 403, 404],
)
def test_permanent_http_errors_are_not_retryable(code):

    assert is_retryable_error(
        service_error(code)
    ) is False


@pytest.mark.parametrize(
    "error",
    [
        TimeoutError("Synthetic timeout"),
        httpx.ReadTimeout("Synthetic timeout"),
        httpx.ConnectError("Synthetic connection error"),
        httpx.RemoteProtocolError("Synthetic protocol error"),
    ],
)
def test_transport_errors_are_retryable(error):

    assert is_retryable_error(error) is True


def test_unexpected_programming_error_is_not_retryable():

    assert is_retryable_error(
        ValueError("Synthetic programming error")
    ) is False


def test_default_model_sequence():

    assert build_model_sequence(PRIMARY) == (
        PRIMARY,
        PRIMARY,
        SECONDARY,
        TERTIARY,
    )


def test_duplicate_fallback_models_are_excluded():

    assert build_model_sequence(
        PRIMARY,
        (
            PRIMARY,
            SECONDARY,
            SECONDARY,
            TERTIARY,
        ),
    ) == (
        PRIMARY,
        PRIMARY,
        SECONDARY,
        TERTIARY,
    )


def test_exponential_backoff_is_bounded():

    with patch(
        "app.ai_reliability.random.uniform",
        return_value=0,
    ):

        delays = [
            calculate_backoff(attempt)
            for attempt in range(1, 5)
        ]

    assert delays == [1.0, 2.0, 4.0, 4.0]


def test_sdk_retries_are_disabled():

    options = build_http_options()

    assert options.timeout == 15000
    assert options.retry_options.attempts == 1


# =====================================================
# RECOVERY AND MODEL FAILOVER
# =====================================================


def test_immediate_primary_success():

    client, generate = make_client([RESPONSE])

    response, model = execute(client)

    assert response is RESPONSE
    assert model == PRIMARY
    assert generate.call_count == 1


def test_primary_retry_recovers_http_503():

    client, generate = make_client([
        service_error(503),
        RESPONSE,
    ])

    response, model = execute(client)

    assert response is RESPONSE
    assert model == PRIMARY
    assert generate.call_count == 2


def test_secondary_model_failover():

    client, generate = make_client([
        service_error(503),
        service_error(503),
        RESPONSE,
    ])

    response, model = execute(client)

    assert response is RESPONSE
    assert model == SECONDARY
    assert generate.call_count == 3

    attempted_models = [
        call.kwargs["model"]
        for call in generate.call_args_list
    ]

    assert attempted_models == [
        PRIMARY,
        PRIMARY,
        SECONDARY,
    ]


def test_tertiary_model_failover():

    client, generate = make_client([
        service_error(503),
        service_error(503),
        service_error(503),
        RESPONSE,
    ])

    response, model = execute(client)

    assert response is RESPONSE
    assert model == TERTIARY
    assert generate.call_count == 4


def test_complete_outage_stops_after_four_attempts():

    client, generate = make_client([
        service_error(503)
        for _ in range(4)
    ])

    with pytest.raises(errors.APIError) as captured:

        execute(client)

    assert captured.value.code == 503
    assert generate.call_count == 4


def test_authentication_failure_stops_immediately():

    client, generate = make_client([
        service_error(401),
    ])

    with pytest.raises(errors.APIError) as captured:

        execute(client)

    assert captured.value.code == 401
    assert generate.call_count == 1


def test_timeout_can_recover():

    client, generate = make_client([
        TimeoutError("Synthetic timeout"),
        RESPONSE,
    ])

    response, model = execute(client)

    assert response is RESPONSE
    assert model == PRIMARY
    assert generate.call_count == 2


def test_custom_attempt_limit_is_enforced():

    client, generate = make_client([
        service_error(503),
        service_error(503),
    ])

    with pytest.raises(errors.APIError):

        execute(
            client,
            policy=ReliabilityPolicy(
                max_attempts=2,
            ),
        )

    assert generate.call_count == 2


def test_original_request_configuration_is_preserved():

    client, generate = make_client([RESPONSE])

    config = types.GenerateContentConfig(
        temperature=0,
    )

    generate_with_recovery(
        client,
        primary_model=PRIMARY,
        contents="Synthetic evidence",
        config=config,
    )

    assert config.http_options is None

    request_config = (
        generate.call_args.kwargs["config"]
    )

    assert request_config is not config
    assert request_config.http_options.timeout <= 15000

    assert (
        request_config.http_options.retry_options.attempts
        == 1
    )


# =====================================================
# RETRY BUDGET PROTECTION
# =====================================================


def test_exhausted_budget_prevents_requests():

    client, generate = make_client([RESPONSE])

    with pytest.raises(ReliabilityBudgetExceeded):

        execute(
            client,
            policy=ReliabilityPolicy(
                total_budget_seconds=0,
            ),
        )

    assert generate.call_count == 0


def test_insufficient_time_prevents_backoff(
    disable_real_backoff,
):

    client, generate = make_client([
        service_error(503),
    ])

    with patch(
        "app.ai_reliability.calculate_backoff",
        return_value=2.0,
    ):

        with pytest.raises(ReliabilityBudgetExceeded):

            execute(
                client,
                policy=ReliabilityPolicy(
                    total_budget_seconds=1.0,
                ),
            )

    assert generate.call_count == 1
    assert disable_real_backoff.call_count == 0


def test_late_response_is_not_accepted():

    client, generate = make_client([RESPONSE])

    telemetry = ReliabilityTelemetry(
        primary_model=PRIMARY,
    )

    # Simulate a response arriving after the deadline
    # without introducing an actual network delay.
    with patch(
        "app.ai_reliability.time.monotonic",
        side_effect=[
            100.0,
            100.0,
            100.0,
            102.0,
            102.0,
            102.0,
            102.0,
        ],
    ):

        with pytest.raises(ReliabilityBudgetExceeded):

            execute(
                client,
                telemetry=telemetry,
                policy=ReliabilityPolicy(
                    total_budget_seconds=1.0,
                ),
            )

    assert generate.call_count == 1
    assert telemetry.outcome == "budget_exhausted"
    assert telemetry.successful_model is None


# =====================================================
# RELIABILITY TELEMETRY
# =====================================================


def test_telemetry_records_successful_failover():

    telemetry = ReliabilityTelemetry(
        primary_model=PRIMARY,
    )

    client, generate = make_client([
        service_error(503),
        service_error(503),
        RESPONSE,
    ])

    execute(
        client,
        telemetry=telemetry,
    )

    metrics = telemetry.to_dict()

    assert metrics["attempt_count"] == 3
    assert metrics["retry_count"] == 2
    assert metrics["failed_attempts"] == 2
    assert metrics["recovered"] is True
    assert metrics["failover_used"] is True
    assert metrics["successful_model"] == SECONDARY
    assert metrics["attempts"][0]["http_status"] == 503


def test_telemetry_records_complete_outage():

    telemetry = ReliabilityTelemetry(
        primary_model=PRIMARY,
    )

    client, generate = make_client([
        service_error(503)
        for _ in range(4)
    ])

    with pytest.raises(errors.APIError):

        execute(
            client,
            telemetry=telemetry,
        )

    metrics = telemetry.to_dict()

    assert metrics["attempt_count"] == 4
    assert metrics["failed_attempts"] == 4
    assert metrics["outcome"] == "unavailable"
    assert metrics["recovered"] is False
    assert metrics["successful_model"] is None


def test_telemetry_records_budget_exhaustion():

    telemetry = ReliabilityTelemetry(
        primary_model=PRIMARY,
    )

    client, generate = make_client([RESPONSE])

    with pytest.raises(ReliabilityBudgetExceeded):

        execute(
            client,
            telemetry=telemetry,
            policy=ReliabilityPolicy(
                total_budget_seconds=0,
            ),
        )

    metrics = telemetry.to_dict()

    assert metrics["attempt_count"] == 0
    assert metrics["outcome"] == "budget_exhausted"


def test_telemetry_collectors_are_independent():

    first = ReliabilityTelemetry(
        primary_model=PRIMARY,
    )

    second = ReliabilityTelemetry(
        primary_model=PRIMARY,
    )

    client, generate = make_client([RESPONSE])

    execute(
        client,
        telemetry=first,
    )

    assert first.request_id != second.request_id
    assert len(first.attempts) == 1
    assert len(second.attempts) == 0
    assert second.outcome == "pending"
