"""Privacy-conscious AI reliability telemetry for ClaimFlow.

Tracks operational performance without storing financial
evidence, document contents, prompts or credentials.

Telemetry is local to an individual AI operation.
"""

from dataclasses import dataclass, field
from uuid import uuid4
import time


@dataclass
class AttemptTelemetry:
    """Diagnostic metadata for one AI request attempt."""

    attempt: int
    model: str
    outcome: str
    latency_seconds: float
    http_status: int | None = None
    error_type: str | None = None


@dataclass
class ReliabilityTelemetry:
    """Collect reliability metrics for one AI operation."""

    primary_model: str

    request_id: str = field(
        default_factory=lambda: str(uuid4())
    )

    started_at: float = field(
        default_factory=time.monotonic,
        repr=False,
    )

    attempts: list[AttemptTelemetry] = field(
        default_factory=list
    )

    successful_model: str | None = None

    outcome: str = "pending"

    total_latency_seconds: float | None = None

    def record_attempt(
        self,
        *,
        model: str,
        outcome: str,
        latency_seconds: float,
        http_status: int | None = None,
        error_type: str | None = None,
    ) -> None:
        """Record one attempt without storing its contents."""

        self.attempts.append(
            AttemptTelemetry(
                attempt=len(self.attempts) + 1,
                model=model,
                outcome=outcome,
                latency_seconds=round(
                    latency_seconds,
                    3,
                ),
                http_status=http_status,
                error_type=error_type,
            )
        )

    def finish(
        self,
        *,
        outcome: str,
        successful_model: str | None = None,
    ) -> None:
        """Finalise the operation's reliability metrics."""

        self.outcome = outcome

        self.successful_model = successful_model

        self.total_latency_seconds = round(
            time.monotonic() - self.started_at,
            3,
        )

    def to_dict(self) -> dict:
        """Return serialisable operational metrics."""

        attempt_count = len(self.attempts)

        retry_count = max(
            0,
            attempt_count - 1,
        )

        failed_attempts = sum(
            attempt.outcome == "failed"
            for attempt in self.attempts
        )

        failover_used = any(
            attempt.model != self.primary_model
            for attempt in self.attempts
        )

        recovered = (
            self.outcome == "success"
            and failed_attempts > 0
        )

        return {
            "request_id": self.request_id,
            "primary_model": self.primary_model,
            "successful_model": self.successful_model,
            "outcome": self.outcome,
            "attempt_count": attempt_count,
            "retry_count": retry_count,
            "failed_attempts": failed_attempts,
            "failover_used": failover_used,
            "recovered": recovered,
            "total_latency_seconds": (
                self.total_latency_seconds
            ),
            "attempts": [
                {
                    "attempt": attempt.attempt,
                    "model": attempt.model,
                    "outcome": attempt.outcome,
                    "latency_seconds": (
                        attempt.latency_seconds
                    ),
                    "http_status": attempt.http_status,
                    "error_type": attempt.error_type,
                }
                for attempt in self.attempts
            ],
        }
