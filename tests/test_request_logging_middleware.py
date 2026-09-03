import json
import logging
from contextlib import contextmanager
from io import StringIO
from types import SimpleNamespace
from typing import Iterator

from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from app.api.request_logging import RequestLoggingMiddleware
from app.core.logging_config import JsonFormatter, REQUEST_LOGGER_NAME
from app.core.model_observability import (
    ModelCallStage,
    execute_observed_chat_completion,
)
from app.core.request_context import (
    REQUEST_ID_HEADER,
    REQUEST_ID_PATTERN,
    get_request_id,
)


@contextmanager
def _capture_request_logs() -> Iterator[StringIO]:
    """把请求日志临时写入内存并在测试后恢复日志器状态。"""
    logger = logging.getLogger(REQUEST_LOGGER_NAME)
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


def _build_test_app() -> FastAPI:
    """创建覆盖成功、校验失败、未知路由和未处理异常的测试应用。"""
    app = FastAPI()
    app.add_middleware(RequestLoggingMiddleware)

    @app.get("/items/{item_id}")
    def get_item(item_id: int) -> dict[str, object]:
        return {
            "item_id": item_id,
            "request_id": get_request_id(),
        }

    @app.get("/boom")
    def raise_unhandled_error() -> None:
        raise RuntimeError("database_url=postgresql://secret")

    @app.get("/broken-response", response_model=dict[str, int])
    def return_invalid_response(request: Request) -> dict[str, object]:
        request.state.business_status = "answered"
        return {"count": None}

    @app.get("/model-call")
    def make_model_call() -> dict[str, str]:
        response = SimpleNamespace(
            model="deepseek-v4-flash",
            usage=SimpleNamespace(
                prompt_tokens=1000,
                prompt_cache_hit_tokens=600,
                prompt_cache_miss_tokens=400,
                completion_tokens=200,
                total_tokens=1200,
            ),
        )
        execute_observed_chat_completion(
            stage=ModelCallStage.QUESTION_PARSING,
            requested_model="deepseek-v4-flash",
            call=lambda: response,
        )
        return {"status": "ok"}

    return app


def _read_single_log(stream: StringIO) -> dict[str, object]:
    """读取并解析测试场景唯一的一条结构化请求日志。"""
    log_lines = stream.getvalue().splitlines()
    assert len(log_lines) == 1
    return json.loads(log_lines[0])


def test_valid_incoming_request_id_reaches_route_response_and_log() -> None:
    app = _build_test_app()
    with _capture_request_logs() as stream:
        response = TestClient(app).get(
            "/items/7",
            headers={REQUEST_ID_HEADER: "web-20260827-001"},
        )

    payload = _read_single_log(stream)
    assert response.status_code == 200
    assert response.json()["request_id"] == "web-20260827-001"
    assert response.headers[REQUEST_ID_HEADER] == "web-20260827-001"
    assert payload["request_id"] == "web-20260827-001"
    assert payload["http_method"] == "GET"
    assert payload["http_route"] == "/items/{item_id}"
    assert payload["http_status"] == 200
    assert payload["duration_ms"] >= 0
    assert payload["model_call_count"] == 0
    assert payload["model_attempt_count"] == 0
    assert payload["model_retry_count"] == 0
    assert payload["gen_ai.usage.input_tokens"] == 0
    assert payload["gen_ai.usage.output_tokens"] == 0
    assert payload["gen_ai.usage.total_tokens"] == 0
    assert payload["estimated_cost_cny"] == 0
    assert payload["model_usage_complete"] is True
    assert payload["cost_estimate_complete"] is True
    assert get_request_id() is None


def test_invalid_incoming_request_id_is_replaced_without_rejecting_request() -> None:
    app = _build_test_app()
    with _capture_request_logs() as stream:
        response = TestClient(app).get(
            "/items/7",
            headers={REQUEST_ID_HEADER: "bad/value"},
        )

    payload = _read_single_log(stream)
    generated_id = response.headers[REQUEST_ID_HEADER]
    assert response.status_code == 200
    assert generated_id != "bad/value"
    assert REQUEST_ID_PATTERN.fullmatch(generated_id)
    assert response.json()["request_id"] == generated_id
    assert payload["request_id"] == generated_id


def test_request_validation_failure_uses_controlled_reason() -> None:
    app = _build_test_app()
    with _capture_request_logs() as stream:
        response = TestClient(app).get("/items/not-an-integer")

    payload = _read_single_log(stream)
    assert response.status_code == 422
    assert payload["level"] == "INFO"
    assert payload["http_route"] == "/items/{item_id}"
    assert payload["failure_reason_code"] == "request_validation_failed"


def test_unmatched_path_does_not_log_raw_path() -> None:
    app = _build_test_app()
    with _capture_request_logs() as stream:
        response = TestClient(app).get("/private-value-that-must-not-be-logged")

    payload = _read_single_log(stream)
    assert response.status_code == 404
    assert "http_route" not in payload
    assert "private-value-that-must-not-be-logged" not in stream.getvalue()


def test_unhandled_exception_returns_safe_500_and_omits_error_message() -> None:
    app = _build_test_app()
    with _capture_request_logs() as stream:
        response = TestClient(app).get("/boom")

    payload = _read_single_log(stream)
    assert response.status_code == 500
    assert response.json() == {"detail": "服务内部错误"}
    assert response.headers[REQUEST_ID_HEADER] == payload["request_id"]
    assert payload["level"] == "ERROR"
    assert payload["failure_reason_code"] == "unhandled_exception"
    assert payload["exception_type"] == "RuntimeError"
    assert "database_url" not in response.text
    assert "database_url" not in stream.getvalue()
    assert "postgresql://secret" not in stream.getvalue()


def test_response_validation_error_discards_tentative_business_status() -> None:
    app = _build_test_app()
    with _capture_request_logs() as stream:
        response = TestClient(app).get("/broken-response")

    payload = _read_single_log(stream)
    assert response.status_code == 500
    assert response.json() == {"detail": "服务内部错误"}
    assert payload["level"] == "ERROR"
    assert payload["failure_reason_code"] == "unhandled_exception"
    assert payload["exception_type"] == "ResponseValidationError"
    assert "business_status" not in payload


def test_request_log_aggregates_observed_model_call() -> None:
    app = _build_test_app()
    with _capture_request_logs() as stream:
        response = TestClient(app).get("/model-call")

    payload = _read_single_log(stream)
    assert response.status_code == 200
    assert payload["model_call_count"] == 1
    assert payload["model_attempt_count"] == 1
    assert payload["model_retry_count"] == 0
    assert payload["gen_ai.usage.input_tokens"] == 1000
    assert payload["gen_ai.usage.output_tokens"] == 200
    assert payload["gen_ai.usage.total_tokens"] == 1200
    assert payload["estimated_cost_cny"] > 0
    assert payload["model_usage_complete"] is True
    assert payload["cost_estimate_complete"] is True
