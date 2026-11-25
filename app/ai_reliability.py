"""Shared reliability policy for ClaimFlow Gemini requests.

This module controls transient failure recovery, bounded
retry attempts and alternative model routing.

Financial validation and approval authority remain outside
this module.
"""

import logging
import random
import time

from dataclasses import dataclass

import httpx

from google.genai import errors, types

from app.ai_telemetry import ReliabilityTelemetry


logger = logging.getLogger(__name__)


# HTTP failures that may be temporary.
RETRYABLE_HTTP_CODES = frozenset({
    408,
    429,
    500,
    502,
    503,
    504,
})


# Alternative models demonstrated through live benchmarking.
DEFAULT_FALLBACK_MODELS = (
    "gemini-3.1-flash-lite",
    "gemini-3.6-flash",
)


@dataclass(frozen=True)
class ReliabilityPolicy:
    """Central configuration for AI request recovery."""

    max_attempts: int = 4

    request_timeout_ms: int = 15000

    total_budget_seconds: float = 45.0

    initial_delay_seconds: float = 1.0

    max_delay_seconds: float = 4.0

    exponential_base: float = 2.0

    jitter_seconds: float = 1.0


DEFAULT_POLICY = ReliabilityPolicy()


def is_retryable_error(error: Exception) -> bool:
    """Determine whether a failure is eligible for recovery.

    Permanent authentication, configuration and programming
    errors must not trigger unnecessary retries.
    """

    if isinstance(error, errors.APIError):
        return error.code in RETRYABLE_HTTP_CODES

    return isinstance(
        error,
        (
            TimeoutError,
            httpx.TimeoutException,
            httpx.NetworkError,
            httpx.RemoteProtocolError,
        ),
    )


def build_model_sequence(
    primary_model: str,
    fallback_models: tuple[str, ...] = DEFAULT_FALLBACK_MODELS,
) -> tuple[str, ...]:
    """Build the ordered model recovery sequence.

    The primary model receives one additional attempt.
    Duplicate fallback models are excluded.
    """

    sequence = [primary_model, primary_model]

    seen = {primary_model}

    for model in fallback_models:

        if model and model not in seen:

            sequence.append(model)

            seen.add(model)

    return tuple(sequence)


def calculate_backoff(
    failed_attempt: int,
    policy: ReliabilityPolicy = DEFAULT_POLICY,
) -> float:
    """Calculate capped exponential backoff with jitter."""

    delay = (
        policy.initial_delay_seconds
        * policy.exponential_base ** max(
            0,
            failed_attempt - 1,
        )
    )

    jitter = random.uniform(
        0,
        policy.jitter_seconds,
    )

    return min(
        policy.max_delay_seconds,
        delay + jitter,
    )


def build_http_options(
    timeout_ms: int = DEFAULT_POLICY.request_timeout_ms,
) -> types.HttpOptions:
    """Configure a single SDK attempt.

    Application-level recovery owns retry decisions.
    This prevents overlapping retry mechanisms.
    """

    return types.HttpOptions(
        timeout=timeout_ms,
        retry_options=types.HttpRetryOptions(
            attempts=1,
        ),
    )


class ReliabilityBudgetExceeded(TimeoutError):
    """Raised when the AI retry time budget is exhausted."""


def generate_with_recovery(
    client,
    *,
    primary_model: str,
    contents: str,
    config: types.GenerateContentConfig,
    fallback_models: tuple[str, ...] = DEFAULT_FALLBACK_MODELS,
    policy: ReliabilityPolicy = DEFAULT_POLICY,
    telemetry: ReliabilityTelemetry | None = None,
):
    """Generate content with controlled retry and model failover.

    Returns:
        A tuple containing the Gemini response and the model
        that successfully generated it.

    Raises:
        The original service error when recovery is exhausted,
        or ReliabilityBudgetExceeded when the retry budget expires.

    This function does not validate financial evidence or
    make claim approval decisions.
    """

    # Step 1: Establish the request time budget.
    started_at = time.monotonic()

    deadline = (
        started_at + policy.total_budget_seconds
    )

    # Step 2: Build the bounded model recovery sequence.
    sequence = build_model_sequence(
        primary_model,
        fallback_models,
    )[:policy.max_attempts]

    if not sequence:
        raise ValueError("No AI attempts configured")

    # Step 3: Execute each permitted attempt.
    for attempt, selected_model in enumerate(
        sequence,
        start=1,
    ):

        remaining_seconds = (
            deadline - time.monotonic()
        )

        if remaining_seconds < 0.001:
            if telemetry is not None:
                telemetry.finish(outcome="budget_exhausted")
            raise ReliabilityBudgetExceeded(
                "AI retry time budget exhausted"
            )

        # Reduce the individual request timeout when
        # the remaining retry budget is smaller.
        timeout_ms = min(
            policy.request_timeout_ms,
            int(remaining_seconds * 1000),
        )

        # Copy the original configuration without
        # changing its prompt or response schema.
        request_config = config.model_copy(
            deep=True,
        )

        # Disable SDK-level retry multiplication.
        request_config.http_options = (
            build_http_options(timeout_ms)
        )

        attempt_started = time.monotonic()

        try:

            response = client.models.generate_content(
                model=selected_model,
                contents=contents,
                config=request_config,
            )

            elapsed = (
                time.monotonic() - attempt_started
            )

            # Do not accept a response arriving after
            # the configured application retry budget.
            if time.monotonic() >= deadline:
                raise ReliabilityBudgetExceeded(
                    "AI response exceeded retry budget"
                )

            logger.info(
                "Gemini request succeeded: "
                "model=%s, attempt=%d, latency=%.2fs",
                selected_model,
                attempt,
                elapsed,
            )

            if telemetry is not None:
                telemetry.record_attempt(
                    model=selected_model,
                    outcome="success",
                    latency_seconds=elapsed,
                )
                telemetry.finish(
                    outcome="success",
                    successful_model=selected_model,
                )

            return response, selected_model

        except ReliabilityBudgetExceeded:
            if telemetry is not None:
                telemetry.record_attempt(
                    model=selected_model,
                    outcome="failed",
                    latency_seconds=(
                        time.monotonic() - attempt_started
                    ),
                    error_type="ReliabilityBudgetExceeded",
                )
                telemetry.finish(outcome="budget_exhausted")
            raise

        except Exception as error:

            code = getattr(error, "code", None)

            retryable = is_retryable_error(error)

            elapsed = (
                time.monotonic() - attempt_started
            )

            # Log diagnostic metadata only.
            # Never log prompts, credentials or receipt text.
            logger.warning(
                "Gemini request failed: "
                "model=%s, attempt=%d, "
                "type=%s, code=%s, "
                "retryable=%s, latency=%.2fs",
                selected_model,
                attempt,
                type(error).__name__,
                code if isinstance(code, int) else "unknown",
                retryable,
                elapsed,
            )

            if telemetry is not None:
                telemetry.record_attempt(
                    model=selected_model,
                    outcome="failed",
                    latency_seconds=elapsed,
                    http_status=(
                        code if isinstance(code, int)
                        else None
                    ),
                    error_type=type(error).__name__,
                )

            # Step 4: Stop on permanent errors or when
            # all permitted attempts have been consumed.
            if not retryable or attempt >= len(sequence):
                if telemetry is not None:
                    telemetry.finish(outcome="unavailable")
                raise

            # Step 5: Calculate controlled backoff.
            delay = calculate_backoff(
                attempt,
                policy,
            )

            remaining_seconds = (
                deadline - time.monotonic()
            )

            # Do not sleep when there is insufficient
            # time remaining for another request.
            if remaining_seconds <= delay + 0.001:
                if telemetry is not None:
                    telemetry.finish(outcome="budget_exhausted")
                raise ReliabilityBudgetExceeded(
                    "Insufficient retry time remaining"
                ) from error

            logger.info(
                "Gemini recovery scheduled: "
                "next_model=%s, delay=%.2fs",
                sequence[attempt],
                delay,
            )

            time.sleep(delay)

    raise RuntimeError(
        "AI recovery sequence ended unexpectedly"
    )
