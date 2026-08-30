import json
import logging
from decimal import Decimal
from io import StringIO

from app.core.logging_config import JsonFormatter
from app.core.request_context import bind_request_id, reset_request_id


def _build_structured_logger(stream: StringIO) -> logging.Logger:
    """创建只写入测试内存流的隔离结构化日志器。"""
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonFormatter())
    logger = logging.getLogger("test.app.request")
    logger.handlers.clear()
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False
    return logger


def test_json_formatter_outputs_confirmed_fields_and_context_request_id() -> None:
    stream = StringIO()
    logger = _build_structured_logger(stream)
    token = bind_request_id("web-20260827-001")
    try:
        logger.info(
            "request_completed",
            extra={
                "event": "request_completed",
                "http_method": "POST",
                "http_route": "/analytics/questions",
                "http_status": 200,
                "duration_ms": 1268.42,
            "business_status": "answered",
            "estimated_cost_cny": Decimal("0.00081200"),
            },
        )
    finally:
        reset_request_id(token)

    payload = json.loads(stream.getvalue())
    assert payload == {
        "timestamp": payload["timestamp"],
        "level": "INFO",
        "logger": "test.app.request",
        "event": "request_completed",
        "request_id": "web-20260827-001",
        "http_method": "POST",
        "http_route": "/analytics/questions",
        "http_status": 200,
        "duration_ms": 1268.42,
        "business_status": "answered",
        "estimated_cost_cny": 0.000812,
    }
    assert payload["timestamp"].endswith("Z")


def test_json_formatter_omits_fields_outside_the_allowlist() -> None:
    stream = StringIO()
    logger = _build_structured_logger(stream)
    logger.warning(
        "request_completed",
        extra={
            "event": "request_completed",
            "http_method": "POST",
            "http_route": "/analytics/questions",
            "http_status": 503,
            "failure_reason_code": "sql_validation_failed",
            "question": "不应进入日志的问题原文",
            "raw_sql": "SELECT secret FROM private_table",
            "api_key": "sk-not-a-real-key",
        },
    )

    log_text = stream.getvalue()
    payload = json.loads(log_text)
    assert payload["failure_reason_code"] == "sql_validation_failed"
    assert "question" not in payload
    assert "raw_sql" not in payload
    assert "api_key" not in payload
    assert "不应进入日志的问题原文" not in log_text
    assert "SELECT secret" not in log_text
    assert "sk-not-a-real-key" not in log_text
