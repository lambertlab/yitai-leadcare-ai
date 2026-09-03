import json
import logging
from contextlib import contextmanager
from datetime import datetime
from io import StringIO
from typing import Iterator
from unittest.mock import Mock

import httpx
import pytest
from fastapi.testclient import TestClient
from openai import APIConnectionError

from app.api import analytics_question_answering
from app.api.analytics_question_answering import (
    AnalyticsQuestionRuntime,
    get_analytics_question_runtime,
    get_analytics_request_at,
)
from app.main import app
from app.core.logging_config import JsonFormatter, REQUEST_LOGGER_NAME
from app.core.model_reliability import ModelRetryPolicy
from app.schemas.analytics_answer import AnalyticsAnswerApplicability
from app.schemas.analytics_query import (
    ClarificationField,
    ClarifyReasonCode,
    Metric,
    QueryIntent,
    RefuseReasonCode,
)
from app.schemas.analytics_query_execution import AnalyticsQueryResult
from app.schemas.analytics_question_answering import (
    AnalyticsQuestionClarificationRequired,
    AnalyticsQuestionFailureReasonCode,
    AnalyticsQuestionRefused,
)
from app.services.analytics_question_answering_service import (
    build_analytics_question_failure_response,
)


REQUEST_AT = datetime.fromisoformat("2026-08-23T12:00:00+08:00")
MODEL_NAME = "deepseek-v4-flash-fake"
QUESTION = "2026 年 7 月新增了多少条线索？"


@contextmanager
def _capture_request_logs() -> Iterator[StringIO]:
    """把真实 API 的请求完成日志临时写入测试内存流。"""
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


def _read_single_request_log(stream: StringIO) -> dict[str, object]:
    """解析一次真实 API 调用产生的唯一请求完成日志。"""
    log_lines = stream.getvalue().splitlines()
    assert len(log_lines) == 1
    return json.loads(log_lines[0])


@pytest.fixture(autouse=True)
def reset_dependency_overrides():
    """保证每个接口测试只使用本案例声明的 FastAPI 依赖替身。"""
    app.dependency_overrides.clear()
    yield
    app.dependency_overrides.clear()


def _override_available_runtime() -> AnalyticsQuestionRuntime:
    """返回不访问网络或数据库的固定问数运行依赖。"""
    return AnalyticsQuestionRuntime(
        client=Mock(),
        model_name=MODEL_NAME,
        session_factory=Mock(),
    )


def _configure_available_dependencies() -> None:
    """为接口测试固定请求时间和可用运行依赖。"""
    app.dependency_overrides[get_analytics_request_at] = lambda: REQUEST_AT
    app.dependency_overrides[get_analytics_question_runtime] = (
        _override_available_runtime
    )


def _answered_response():
    """构造已通过 U9 合同的最小新增线索数公共回答。"""
    from app.schemas.analytics_answer import (
        AnalyticsAnswerDataSource,
        AnalyticsAnswerSucceeded,
        AnalyticsSafeDataSource,
    )

    return AnalyticsAnswerSucceeded(
        status="answered",
        applicability=AnalyticsAnswerApplicability.APPLICABLE,
        request_at=REQUEST_AT,
        query_intent=QueryIntent(
            metric=Metric.NEW_LEAD_COUNT,
            cohort_start_at=datetime.fromisoformat(
                "2026-07-01T00:00:00+08:00"
            ),
            cohort_end_at=datetime.fromisoformat(
                "2026-08-01T00:00:00+08:00"
            ),
        ),
        metric_name="新增线索数",
        metric_definition="统计指定建档批次内的去重新增线索数。",
        summary="2026 年 7 月新增线索6条。",
        result=AnalyticsQueryResult(
            columns=("new_lead_count",),
            rows=({"new_lead_count": 6},),
            row_count=1,
        ),
        data_sources=(
            AnalyticsAnswerDataSource(
                safe_object=AnalyticsSafeDataSource.LEADS,
                display_name="线索安全分析视图",
            ),
        ),
    )


def test_openapi_exposes_analytics_question_endpoint() -> None:
    operation = app.openapi()["paths"]["/analytics/questions"]["post"]

    assert "智能问数" in operation["tags"]
    assert "200" in operation["responses"]
    assert "422" in operation["responses"]
    assert "503" in operation["responses"]


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"question": "   "},
        {"question": "问" * 1001},
        {"question": QUESTION, "sql": "SELECT 1"},
    ],
)
def test_invalid_request_returns_422_before_public_service(
    monkeypatch: pytest.MonkeyPatch,
    payload: dict[str, object],
) -> None:
    _configure_available_dependencies()
    answering_mock = Mock()
    monkeypatch.setattr(
        analytics_question_answering,
        "answer_analytics_question",
        answering_mock,
    )

    response = TestClient(app).post("/analytics/questions", json=payload)

    assert response.status_code == 422
    answering_mock.assert_not_called()


@pytest.mark.parametrize(
    ("public_result", "expected_status"),
    [
        (_answered_response(), "answered"),
        (
            AnalyticsQuestionClarificationRequired(
                status="clarification_required",
                request_at=REQUEST_AT,
                reason_code=ClarifyReasonCode.MISSING_TIME_RANGE,
                clarification_fields=(
                    ClarificationField.COHORT_TIME_RANGE,
                ),
                message="请提供明确的线索建档时间范围。",
            ),
            "clarification_required",
        ),
        (
            AnalyticsQuestionRefused(
                status="refused",
                request_at=REQUEST_AT,
                reason_code=RefuseReasonCode.MEDICAL_JUDGMENT_REQUEST,
                message="当前系统不提供医疗判断。",
            ),
            "refused",
        ),
    ],
)
def test_business_result_returns_200(
    monkeypatch: pytest.MonkeyPatch,
    public_result,
    expected_status: str,
) -> None:
    _configure_available_dependencies()
    answering_mock = Mock(return_value=public_result)
    monkeypatch.setattr(
        analytics_question_answering,
        "answer_analytics_question",
        answering_mock,
    )

    with _capture_request_logs() as stream:
        response = TestClient(app).post(
            "/analytics/questions",
            json={"question": f"  {QUESTION}  "},
        )

    request_log = _read_single_request_log(stream)
    assert response.status_code == 200
    assert response.json()["status"] == expected_status
    assert request_log["business_status"] == expected_status
    assert "failure_reason_code" not in request_log
    answering_call = answering_mock.call_args.kwargs
    assert answering_call["question"] == QUESTION
    assert answering_call["request_at"] == REQUEST_AT
    assert answering_call["model_name"] == MODEL_NAME


def test_controlled_system_failure_returns_503(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _configure_available_dependencies()
    public_failure = build_analytics_question_failure_response(
        AnalyticsQuestionFailureReasonCode.SQL_VALIDATION_FAILED,
        REQUEST_AT,
    )
    monkeypatch.setattr(
        analytics_question_answering,
        "answer_analytics_question",
        Mock(return_value=public_failure),
    )

    with _capture_request_logs() as stream:
        response = TestClient(app).post(
            "/analytics/questions",
            json={"question": QUESTION},
        )

    request_log = _read_single_request_log(stream)
    assert response.status_code == 503
    response_body = response.json()
    assert response_body == public_failure.model_dump(mode="json")
    assert set(response_body) == {
        "status",
        "request_at",
        "reason_code",
        "message",
    }
    assert "select" not in response.text.lower()
    assert "raw_sql" not in response.text
    assert "traceback" not in response.text.lower()
    assert request_log["business_status"] == "failed"
    assert request_log["failure_reason_code"] == "sql_validation_failed"


def test_unavailable_runtime_returns_503_without_calling_service(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app.dependency_overrides[get_analytics_request_at] = lambda: REQUEST_AT
    app.dependency_overrides[get_analytics_question_runtime] = lambda: None
    answering_mock = Mock()
    monkeypatch.setattr(
        analytics_question_answering,
        "answer_analytics_question",
        answering_mock,
    )

    with _capture_request_logs() as stream:
        response = TestClient(app).post(
            "/analytics/questions",
            json={"question": QUESTION},
        )

    request_log = _read_single_request_log(stream)
    assert response.status_code == 503
    assert response.json()["reason_code"] == "service_unavailable"
    assert response.json()["request_at"] == REQUEST_AT.isoformat()
    answering_mock.assert_not_called()
    assert request_log["business_status"] == "failed"
    assert request_log["failure_reason_code"] == "service_unavailable"


def test_question_parsing_retry_exhaustion_returns_safe_503_and_counts_attempts(
) -> None:
    client = Mock()
    provider_request = httpx.Request(
        "POST",
        "https://secret-provider.test",
    )
    client.chat.completions.create.side_effect = (
        APIConnectionError(message="first secret", request=provider_request),
        APIConnectionError(message="last secret", request=provider_request),
    )
    runtime = AnalyticsQuestionRuntime(
        client=client,
        model_name=MODEL_NAME,
        session_factory=Mock(),
        retry_policy=ModelRetryPolicy(
            max_attempts=2,
            base_delay_seconds=0,
            max_delay_seconds=0,
            jitter_max_seconds=0,
        ),
    )
    app.dependency_overrides[get_analytics_request_at] = lambda: REQUEST_AT
    app.dependency_overrides[get_analytics_question_runtime] = lambda: runtime

    with _capture_request_logs() as stream:
        response = TestClient(app).post(
            "/analytics/questions",
            json={"question": QUESTION},
        )

    request_log = _read_single_request_log(stream)
    assert response.status_code == 503
    assert response.json()["reason_code"] == "question_parsing_failed"
    assert "secret" not in response.text
    assert "secret-provider" not in response.text
    assert client.chat.completions.create.call_count == 2
    assert request_log["business_status"] == "failed"
    assert request_log["failure_reason_code"] == "question_parsing_failed"
    assert request_log["model_call_count"] == 1
    assert request_log["model_attempt_count"] == 2
    assert request_log["model_retry_count"] == 1
    assert request_log["model_usage_complete"] is False
    assert request_log["cost_estimate_complete"] is False


def test_runtime_provider_reuses_process_scoped_resources() -> None:
    app_runtime = Mock()
    app_runtime.settings.deepseek_model = MODEL_NAME

    runtime = get_analytics_question_runtime(app_runtime)

    assert runtime.client is app_runtime.deepseek_client
    assert runtime.model_name == MODEL_NAME
    assert runtime.session_factory is app_runtime.analytics_reader_session_factory
    assert runtime.retry_policy is app_runtime.model_retry_policy
