import json
import logging
from contextlib import contextmanager
from datetime import datetime
from decimal import Decimal
from io import StringIO
from types import SimpleNamespace
from typing import Iterator
from unittest.mock import Mock

import httpx
import pytest
from openai import APIConnectionError, APIStatusError

from app.core import model_observability
from app.core.logging_config import JsonFormatter, MODEL_LOGGER_NAME
from app.core.model_observability import (
    ModelCallStage,
    bind_model_request_usage,
    execute_observed_chat_completion,
    extract_model_token_usage,
    get_model_request_usage_summary,
    reset_model_request_usage,
)
from app.core.request_context import bind_request_id, reset_request_id


@contextmanager
def _capture_model_logs() -> Iterator[StringIO]:
    """把模型调用日志临时写入内存，并恢复日志器原始状态。"""
    logger = logging.getLogger(MODEL_LOGGER_NAME)
    original_handlers = logger.handlers[:]
    original_level = logger.level
    original_propagate = logger.propagate
    original_disabled = logger.disabled
    stream = StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonFormatter())
    logger.handlers = [handler]
    logger.setLevel(logging.INFO)
    logger.propagate = False
    logger.disabled = False
    try:
        yield stream
    finally:
        logger.handlers = original_handlers
        logger.setLevel(original_level)
        logger.propagate = original_propagate
        logger.disabled = original_disabled


@contextmanager
def _request_observation_context() -> Iterator[None]:
    """绑定测试请求 ID 与独立模型累计器，并在结束后恢复。"""
    request_id_token = bind_request_id("u5-observation-001")
    usage_token = bind_model_request_usage()
    try:
        yield
    finally:
        reset_model_request_usage(usage_token)
        reset_request_id(request_id_token)


def _response_with_usage(
    *,
    include_cache_breakdown: bool = True,
) -> SimpleNamespace:
    """构造可覆盖完整或缺失缓存拆分的供应商响应。"""
    usage_fields: dict[str, object] = {
        "prompt_tokens": 1000,
        "completion_tokens": 200,
        "total_tokens": 1200,
        "completion_tokens_details": SimpleNamespace(
            reasoning_tokens=80,
        ),
    }
    if include_cache_breakdown:
        usage_fields.update(
            {
                "prompt_cache_hit_tokens": 600,
                "prompt_cache_miss_tokens": 400,
            }
        )
    return SimpleNamespace(
        model="deepseek-v4-flash",
        usage=SimpleNamespace(**usage_fields),
    )


def _fix_peak_call_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    """把调用时间固定在北京时间 09:00，并提供 250ms 单调耗时。"""
    monkeypatch.setattr(
        model_observability,
        "_utc_now",
        lambda: datetime.fromisoformat("2026-08-28T01:00:00+00:00"),
    )
    clock_values = iter((100.0, 100.25))
    monkeypatch.setattr(
        model_observability,
        "perf_counter",
        lambda: next(clock_values),
    )


def test_success_logs_actual_usage_cost_and_request_summary(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _fix_peak_call_clock(monkeypatch)
    response = _response_with_usage()

    with _request_observation_context(), _capture_model_logs() as stream:
        actual = execute_observed_chat_completion(
            stage=ModelCallStage.QUESTION_PARSING,
            requested_model="deepseek-v4-flash",
            call=lambda: response,
        )
        summary = get_model_request_usage_summary()

    payload = json.loads(stream.getvalue())
    assert actual is response
    assert payload["event"] == "model_call_completed"
    assert payload["request_id"] == "u5-observation-001"
    assert payload["model_call_stage"] == "question_parsing"
    assert payload["model_call_status"] == "succeeded"
    assert payload["model_attempt_number"] == 1
    assert payload["model_max_attempts"] == 2
    assert payload["gen_ai.provider.name"] == "deepseek"
    assert payload["gen_ai.operation.name"] == "chat"
    assert payload["gen_ai.request.model"] == "deepseek-v4-flash"
    assert payload["gen_ai.response.model"] == "deepseek-v4-flash"
    assert payload["duration_ms"] == 250.0
    assert payload["gen_ai.usage.input_tokens"] == 1000
    assert payload["gen_ai.usage.cache_read.input_tokens"] == 600
    assert payload["deepseek.usage.cache_miss.input_tokens"] == 400
    assert payload["gen_ai.usage.output_tokens"] == 200
    assert payload["gen_ai.usage.reasoning.output_tokens"] == 80
    assert payload["gen_ai.usage.total_tokens"] == 1200
    assert payload["pricing_tier"] == "peak"
    assert payload["cost_estimate_basis"] == "provider_cache_breakdown"
    assert payload["estimated_cost_cny"] == 0.001624
    assert payload["cost_estimate_complete"] is True
    assert summary.model_call_count == 1
    assert summary.model_attempt_count == 1
    assert summary.model_retry_count == 0
    assert summary.input_tokens == 1000
    assert summary.output_tokens == 200
    assert summary.total_tokens == 1200
    assert summary.estimated_cost_cny is not None
    assert summary.model_usage_complete is True
    assert summary.cost_estimate_complete is True


def test_failed_call_logs_safe_unknown_and_reraises_original_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _fix_peak_call_clock(monkeypatch)

    def fail_call() -> object:
        raise RuntimeError("sk-secret prompt 原文不应进入日志")

    with _request_observation_context(), _capture_model_logs() as stream:
        with pytest.raises(RuntimeError, match="sk-secret"):
            execute_observed_chat_completion(
                stage=ModelCallStage.SQL_GENERATION,
                requested_model="deepseek-v4-flash",
                call=fail_call,
            )
        summary = get_model_request_usage_summary()

    log_text = stream.getvalue()
    payload = json.loads(log_text)
    assert payload["level"] == "WARNING"
    assert payload["model_call_status"] == "failed"
    assert payload["exception_type"] == "RuntimeError"
    assert payload["model_failure_reason_code"] == "unknown_provider_error"
    assert payload["model_retry_decision"] == "non_retryable"
    assert payload["cost_estimate_basis"] == "unavailable"
    assert "estimated_cost_cny" not in payload
    assert "sk-secret" not in log_text
    assert "prompt 原文" not in log_text
    assert summary.model_call_count == 1
    assert summary.model_attempt_count == 1
    assert summary.model_retry_count == 0
    assert summary.input_tokens is None
    assert summary.estimated_cost_cny is None
    assert summary.model_usage_complete is False
    assert summary.cost_estimate_complete is False


def test_missing_usage_keeps_success_response_but_marks_summary_unknown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _fix_peak_call_clock(monkeypatch)
    response = SimpleNamespace(
        model="deepseek-v4-flash",
        usage=None,
    )

    with _request_observation_context(), _capture_model_logs() as stream:
        actual = execute_observed_chat_completion(
            stage=ModelCallStage.LEAD_DRAFT_GENERATION,
            requested_model="deepseek-v4-flash",
            call=lambda: response,
        )
        summary = get_model_request_usage_summary()

    payload = json.loads(stream.getvalue())
    assert actual is response
    assert payload["model_call_status"] == "succeeded"
    assert payload["cost_estimate_basis"] == "unavailable"
    assert "gen_ai.usage.input_tokens" not in payload
    assert summary.model_call_count == 1
    assert summary.input_tokens is None
    assert summary.estimated_cost_cny is None
    assert summary.model_usage_complete is False
    assert summary.cost_estimate_complete is False


def test_request_summary_keeps_known_subtotal_when_another_call_is_unknown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        model_observability,
        "_utc_now",
        lambda: datetime.fromisoformat("2026-08-28T01:00:00+00:00"),
    )
    clock_values = iter((100.0, 100.25, 101.0, 101.1))
    monkeypatch.setattr(
        model_observability,
        "perf_counter",
        lambda: next(clock_values),
    )
    response_without_usage = SimpleNamespace(
        model="deepseek-v4-flash",
        usage=None,
    )

    with _request_observation_context(), _capture_model_logs():
        execute_observed_chat_completion(
            stage=ModelCallStage.QUESTION_PARSING,
            requested_model="deepseek-v4-flash",
            call=_response_with_usage,
        )
        execute_observed_chat_completion(
            stage=ModelCallStage.SQL_GENERATION,
            requested_model="deepseek-v4-flash",
            call=lambda: response_without_usage,
        )
        summary = get_model_request_usage_summary()

    assert summary.model_call_count == 2
    assert summary.input_tokens == 1000
    assert summary.output_tokens == 200
    assert summary.total_tokens == 1200
    assert summary.estimated_cost_cny == Decimal("0.001624")
    assert summary.model_usage_complete is False
    assert summary.cost_estimate_complete is False


def test_missing_cache_breakdown_keeps_tokens_and_uses_upper_bound(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        model_observability,
        "_utc_now",
        lambda: datetime.fromisoformat("2026-08-28T00:30:00+00:00"),
    )
    clock_values = iter((100.0, 100.1))
    monkeypatch.setattr(
        model_observability,
        "perf_counter",
        lambda: next(clock_values),
    )

    with _request_observation_context(), _capture_model_logs() as stream:
        execute_observed_chat_completion(
            stage=ModelCallStage.QUESTION_PARSING,
            requested_model="deepseek-v4-flash",
            call=lambda: _response_with_usage(
                include_cache_breakdown=False,
            ),
        )
        summary = get_model_request_usage_summary()

    payload = json.loads(stream.getvalue())
    assert payload["cost_estimate_basis"] == "cache_miss_upper_bound"
    assert payload["estimated_cost_cny"] == 0.0014
    assert payload["cost_estimate_complete"] is False
    assert summary.input_tokens == 1000
    assert summary.model_usage_complete is True
    assert summary.cost_estimate_complete is False


def test_unknown_model_keeps_usage_but_cost_is_unknown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _fix_peak_call_clock(monkeypatch)

    with _request_observation_context(), _capture_model_logs() as stream:
        execute_observed_chat_completion(
            stage=ModelCallStage.QUESTION_PARSING,
            requested_model="unpriced-model",
            call=_response_with_usage,
        )
        summary = get_model_request_usage_summary()

    payload = json.loads(stream.getvalue())
    assert payload["gen_ai.request.model"] == "unpriced-model"
    assert payload["cost_estimate_basis"] == "unavailable"
    assert "pricing_version" not in payload
    assert "pricing_tier" not in payload
    assert "estimated_cost_cny" not in payload
    assert summary.input_tokens == 1000
    assert summary.model_usage_complete is True
    assert summary.estimated_cost_cny is None
    assert summary.cost_estimate_complete is False


def test_observation_failure_does_not_change_successful_business_result(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _fix_peak_call_clock(monkeypatch)
    response = _response_with_usage()
    monkeypatch.setattr(
        model_observability,
        "_publish_observation_safely",
        lambda observation: (_ for _ in ()).throw(RuntimeError("observer")),
    )

    actual = execute_observed_chat_completion(
        stage=ModelCallStage.QUESTION_PARSING,
        requested_model="deepseek-v4-flash",
        call=lambda: response,
    )

    assert actual is response


def test_extractor_rejects_partial_cache_breakdown() -> None:
    response = SimpleNamespace(
        usage=SimpleNamespace(
            prompt_tokens=1000,
            prompt_cache_hit_tokens=600,
            completion_tokens=200,
            total_tokens=1200,
        )
    )

    assert extract_model_token_usage(response) is None


def test_connection_failure_retries_once_then_returns_success(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        model_observability,
        "_utc_now",
        lambda: datetime.fromisoformat("2026-08-28T01:00:00+00:00"),
    )
    clock_values = iter((100.0, 100.1, 101.0, 101.2))
    monkeypatch.setattr(
        model_observability,
        "perf_counter",
        lambda: next(clock_values),
    )
    monkeypatch.setattr(model_observability, "uniform", lambda start, end: 0.2)
    sleep_mock = Mock()
    monkeypatch.setattr(model_observability, "sleep", sleep_mock)
    request = httpx.Request("POST", "https://example.test")
    outcomes = iter(
        (
            APIConnectionError(request=request),
            _response_with_usage(),
        )
    )

    def call() -> object:
        outcome = next(outcomes)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    with _request_observation_context(), _capture_model_logs() as stream:
        response = execute_observed_chat_completion(
            stage=ModelCallStage.QUESTION_PARSING,
            requested_model="deepseek-v4-flash",
            call=call,
        )
        summary = get_model_request_usage_summary()

    payloads = [json.loads(line) for line in stream.getvalue().splitlines()]
    assert response.model == "deepseek-v4-flash"
    assert len(payloads) == 2
    assert payloads[0]["model_call_status"] == "failed"
    assert payloads[0]["model_attempt_number"] == 1
    assert payloads[0]["model_failure_reason_code"] == "connection_error"
    assert payloads[0]["model_retry_decision"] == "scheduled"
    assert payloads[0]["model_retry_delay_ms"] == 700
    assert payloads[0]["model_retry_delay_source"] == "policy_backoff"
    assert payloads[1]["model_call_status"] == "succeeded"
    assert payloads[1]["model_attempt_number"] == 2
    sleep_mock.assert_called_once_with(0.7)
    assert summary.model_call_count == 1
    assert summary.model_attempt_count == 2
    assert summary.model_retry_count == 1
    assert summary.input_tokens == 1000
    assert summary.model_usage_complete is False
    assert summary.cost_estimate_complete is False


def test_retryable_failure_reraises_last_original_error_after_exhaustion(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        model_observability,
        "_utc_now",
        lambda: datetime.fromisoformat("2026-08-28T01:00:00+00:00"),
    )
    clock_values = iter((100.0, 100.1, 101.0, 101.2))
    monkeypatch.setattr(
        model_observability,
        "perf_counter",
        lambda: next(clock_values),
    )
    monkeypatch.setattr(model_observability, "uniform", lambda start, end: 0.0)
    sleep_mock = Mock()
    monkeypatch.setattr(model_observability, "sleep", sleep_mock)
    request = httpx.Request("POST", "https://example.test")
    first_error = APIConnectionError(message="first", request=request)
    last_error = APIConnectionError(message="last", request=request)
    errors = iter((first_error, last_error))

    def call() -> object:
        raise next(errors)

    with _request_observation_context(), _capture_model_logs() as stream:
        with pytest.raises(APIConnectionError) as captured:
            execute_observed_chat_completion(
                stage=ModelCallStage.SQL_GENERATION,
                requested_model="deepseek-v4-flash",
                call=call,
            )
        summary = get_model_request_usage_summary()

    payloads = [json.loads(line) for line in stream.getvalue().splitlines()]
    assert captured.value is last_error
    assert payloads[0]["model_retry_decision"] == "scheduled"
    assert payloads[1]["model_retry_decision"] == "attempts_exhausted"
    sleep_mock.assert_called_once_with(0.5)
    assert summary.model_call_count == 1
    assert summary.model_attempt_count == 2
    assert summary.model_retry_count == 1


def test_non_retryable_status_does_not_sleep_or_make_second_attempt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _fix_peak_call_clock(monkeypatch)
    sleep_mock = Mock()
    monkeypatch.setattr(model_observability, "sleep", sleep_mock)
    request = httpx.Request("POST", "https://example.test")
    response = httpx.Response(401, request=request)
    original_error = APIStatusError(
        "secret error body",
        response=response,
        body=None,
    )
    call_mock = Mock(side_effect=original_error)

    with _capture_model_logs() as stream:
        with pytest.raises(APIStatusError) as captured:
            execute_observed_chat_completion(
                stage=ModelCallStage.LEAD_DRAFT_GENERATION,
                requested_model="deepseek-v4-flash",
                call=call_mock,
            )

    payload = json.loads(stream.getvalue())
    assert captured.value is original_error
    assert payload["model_failure_reason_code"] == "authentication_failed"
    assert payload["model_retry_decision"] == "non_retryable"
    assert "secret error body" not in stream.getvalue()
    call_mock.assert_called_once_with()
    sleep_mock.assert_not_called()
