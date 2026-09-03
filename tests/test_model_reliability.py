from datetime import datetime, timezone

import httpx
import pytest
from openai import APIConnectionError, APIStatusError, APITimeoutError

from app.core.model_reliability import (
    ModelFailureClassification,
    ModelFailureReasonCode,
    ModelRetryDecision,
    ModelRetryDelaySource,
    ModelRetryPolicy,
    classify_model_call_failure,
    decide_model_retry,
)


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (
            APITimeoutError(httpx.Request("POST", "https://example.test")),
            ModelFailureClassification(
                reason_code=ModelFailureReasonCode.TIMEOUT,
                retryable=True,
            ),
        ),
        (
            APIConnectionError(
                request=httpx.Request("POST", "https://example.test")
            ),
            ModelFailureClassification(
                reason_code=ModelFailureReasonCode.CONNECTION_ERROR,
                retryable=True,
            ),
        ),
    ],
)
def test_classify_network_failure(
    error: Exception,
    expected: ModelFailureClassification,
) -> None:
    assert classify_model_call_failure(error) == expected


@pytest.mark.parametrize(
    ("status_code", "reason_code", "retryable"),
    [
        (408, ModelFailureReasonCode.TIMEOUT, True),
        (429, ModelFailureReasonCode.RATE_LIMITED, True),
        (500, ModelFailureReasonCode.PROVIDER_SERVER_ERROR, True),
        (502, ModelFailureReasonCode.PROVIDER_SERVER_ERROR, True),
        (503, ModelFailureReasonCode.PROVIDER_SERVER_ERROR, True),
        (504, ModelFailureReasonCode.PROVIDER_SERVER_ERROR, True),
        (400, ModelFailureReasonCode.INVALID_REQUEST, False),
        (422, ModelFailureReasonCode.INVALID_REQUEST, False),
        (401, ModelFailureReasonCode.AUTHENTICATION_FAILED, False),
        (402, ModelFailureReasonCode.INSUFFICIENT_BALANCE, False),
        (403, ModelFailureReasonCode.PERMISSION_DENIED, False),
        (404, ModelFailureReasonCode.RESOURCE_NOT_FOUND, False),
        (409, ModelFailureReasonCode.UNKNOWN_PROVIDER_ERROR, False),
        (418, ModelFailureReasonCode.UNKNOWN_PROVIDER_ERROR, False),
    ],
)
def test_classify_http_status_failure(
    status_code: int,
    reason_code: ModelFailureReasonCode,
    retryable: bool,
) -> None:
    request = httpx.Request("POST", "https://example.test")
    response = httpx.Response(status_code, request=request)
    error = APIStatusError("safe test error", response=response, body=None)

    assert classify_model_call_failure(error) == ModelFailureClassification(
        reason_code=reason_code,
        retryable=retryable,
    )


def test_unknown_exception_defaults_to_non_retryable() -> None:
    classification = classify_model_call_failure(RuntimeError("do not log me"))

    assert classification == ModelFailureClassification(
        reason_code=ModelFailureReasonCode.UNKNOWN_PROVIDER_ERROR,
        retryable=False,
    )


def _status_error(
    status_code: int,
    *,
    retry_after: str | None = None,
) -> APIStatusError:
    request = httpx.Request("POST", "https://example.test")
    headers = {} if retry_after is None else {"Retry-After": retry_after}
    response = httpx.Response(
        status_code,
        request=request,
        headers=headers,
    )
    return APIStatusError("safe test error", response=response, body=None)


def test_retryable_failure_uses_policy_backoff_when_header_is_missing() -> None:
    plan = decide_model_retry(
        error=_status_error(503),
        attempt_number=1,
        policy=ModelRetryPolicy(),
        jitter_seconds=0.2,
        now=datetime(2026, 8, 30, tzinfo=timezone.utc),
    )

    assert plan.classification.reason_code == (
        ModelFailureReasonCode.PROVIDER_SERVER_ERROR
    )
    assert plan.decision == ModelRetryDecision.SCHEDULED
    assert plan.delay_seconds == 0.7
    assert plan.delay_source == ModelRetryDelaySource.POLICY_BACKOFF


@pytest.mark.parametrize("retry_after", [None, "", "invalid", "0", "-1"])
def test_invalid_retry_after_falls_back_to_policy_backoff(
    retry_after: str | None,
) -> None:
    plan = decide_model_retry(
        error=_status_error(429, retry_after=retry_after),
        attempt_number=1,
        policy=ModelRetryPolicy(),
        jitter_seconds=0.1,
        now=datetime(2026, 8, 30, tzinfo=timezone.utc),
    )

    assert plan.decision == ModelRetryDecision.SCHEDULED
    assert plan.delay_seconds == 0.6
    assert plan.delay_source == ModelRetryDelaySource.POLICY_BACKOFF


def test_valid_retry_after_is_used_without_jitter() -> None:
    plan = decide_model_retry(
        error=_status_error(429, retry_after="2"),
        attempt_number=1,
        policy=ModelRetryPolicy(),
        jitter_seconds=0.2,
        now=datetime(2026, 8, 30, tzinfo=timezone.utc),
    )

    assert plan.decision == ModelRetryDecision.SCHEDULED
    assert plan.delay_seconds == 2
    assert plan.delay_source == ModelRetryDelaySource.PROVIDER_RETRY_AFTER


def test_valid_retry_after_http_date_is_supported() -> None:
    plan = decide_model_retry(
        error=_status_error(
            503,
            retry_after="Sun, 30 Aug 2026 00:00:04 GMT",
        ),
        attempt_number=1,
        policy=ModelRetryPolicy(),
        jitter_seconds=0.2,
        now=datetime(2026, 8, 30, tzinfo=timezone.utc),
    )

    assert plan.decision == ModelRetryDecision.SCHEDULED
    assert plan.delay_seconds == 4
    assert plan.delay_source == ModelRetryDelaySource.PROVIDER_RETRY_AFTER


def test_retry_after_over_budget_stops_without_scheduling_delay() -> None:
    plan = decide_model_retry(
        error=_status_error(429, retry_after="6"),
        attempt_number=1,
        policy=ModelRetryPolicy(),
        jitter_seconds=0.2,
        now=datetime(2026, 8, 30, tzinfo=timezone.utc),
    )

    assert plan.decision == ModelRetryDecision.RETRY_DELAY_EXCEEDS_BUDGET
    assert plan.delay_seconds is None
    assert plan.delay_source is None


def test_last_attempt_stops_before_reading_retry_after() -> None:
    plan = decide_model_retry(
        error=_status_error(503, retry_after="1"),
        attempt_number=2,
        policy=ModelRetryPolicy(),
        jitter_seconds=0.2,
        now=datetime(2026, 8, 30, tzinfo=timezone.utc),
    )

    assert plan.decision == ModelRetryDecision.ATTEMPTS_EXHAUSTED
    assert plan.delay_seconds is None
    assert plan.delay_source is None


def test_non_retryable_failure_stops_on_first_attempt() -> None:
    plan = decide_model_retry(
        error=_status_error(401, retry_after="1"),
        attempt_number=1,
        policy=ModelRetryPolicy(),
        jitter_seconds=0.2,
        now=datetime(2026, 8, 30, tzinfo=timezone.utc),
    )

    assert plan.classification.reason_code == (
        ModelFailureReasonCode.AUTHENTICATION_FAILED
    )
    assert plan.decision == ModelRetryDecision.NON_RETRYABLE
    assert plan.delay_seconds is None
    assert plan.delay_source is None
