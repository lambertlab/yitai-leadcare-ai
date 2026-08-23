from datetime import datetime
from unittest.mock import Mock

import pytest

from app.schemas.analytics_answer import (
    AnalyticsAnswerFailed,
    AnalyticsAnswerFailureReasonCode,
)
from app.schemas.analytics_query import (
    ClarificationField,
    ClarifyDecision,
    ClarifyReasonCode,
    Metric,
    QueryDecision,
    QueryIntent,
    RefuseDecision,
    RefuseReasonCode,
)
from app.schemas.analytics_query_execution import (
    AnalyticsQueryExecutionFailed,
    AnalyticsQueryExecutionReasonCode,
    AnalyticsQueryExecutionSucceeded,
    AnalyticsQueryResult,
)
from app.schemas.analytics_question_answering import (
    AnalyticsQuestionClarificationRequired,
    AnalyticsQuestionFailed,
    AnalyticsQuestionFailureReasonCode,
    AnalyticsQuestionRefused,
)
from app.schemas.analytics_question_parsing import (
    AnalyticsQuestionParsingCandidate,
    AnalyticsQuestionParsingFailed,
    AnalyticsQuestionParsingFailureCode,
    AnalyticsQuestionParsingSucceeded,
)
from app.schemas.analytics_sql_validation import (
    SqlValidationAccepted,
    SqlValidationReasonCode,
    SqlValidationRejected,
    ValidatedSqlQuery,
)
from app.services import analytics_question_answering_service
from app.services.analytics_question_answering_service import (
    ANALYTICS_QUESTION_FAILURE_MESSAGES,
    answer_analytics_question,
)
from app.services.analytics_sql_generation_service import (
    SqlGenerationCandidate,
)


REQUEST_AT = datetime.fromisoformat("2026-08-23T12:00:00+08:00")
MODEL_NAME = "deepseek-v4-flash-fake"
QUESTION = "2026 年 7 月新增了多少条线索？"
RAW_SQL = "SELECT count(DISTINCT lead_id) AS new_lead_count FROM analytics_safe.leads"
QUERY_INTENT = QueryIntent(
    metric=Metric.NEW_LEAD_COUNT,
    cohort_start_at=datetime.fromisoformat("2026-07-01T00:00:00+08:00"),
    cohort_end_at=datetime.fromisoformat("2026-08-01T00:00:00+08:00"),
)
QUERY_DECISION = QueryDecision(route="query", intent=QUERY_INTENT)
QUERY_EXECUTION_SUCCEEDED = AnalyticsQueryExecutionSucceeded(
    status="succeeded",
    result=AnalyticsQueryResult(
        columns=("new_lead_count",),
        rows=({"new_lead_count": 6},),
        row_count=1,
    ),
)


def _parsing_succeeded(
    decision: QueryDecision | ClarifyDecision | RefuseDecision,
) -> AnalyticsQuestionParsingSucceeded:
    """构造已经通过解析合同和请求上下文收束的测试结果。"""
    return AnalyticsQuestionParsingSucceeded(
        status="succeeded",
        candidate=AnalyticsQuestionParsingCandidate(
            raw_output=decision.model_dump_json(),
            model_name=MODEL_NAME,
        ),
        candidate_decision=decision,
        resolved_decision=decision,
    )


def _call_service(*, session_factory: Mock | None = None):
    """使用固定可信请求上下文调用公共问数编排服务。"""
    return answer_analytics_question(
        question=QUESTION,
        request_at=REQUEST_AT,
        client=Mock(),
        model_name=MODEL_NAME,
        session_factory=session_factory,
    )


@pytest.mark.parametrize(
    "reason_code",
    list(AnalyticsQuestionFailureReasonCode),
)
def test_public_failure_messages_cover_every_code(
    reason_code: AnalyticsQuestionFailureReasonCode,
) -> None:
    assert ANALYTICS_QUESTION_FAILURE_MESSAGES[reason_code].strip()
    assert reason_code.value not in ANALYTICS_QUESTION_FAILURE_MESSAGES[reason_code]


@pytest.mark.parametrize("parsing_raises", [False, True])
def test_parsing_failure_is_safely_collapsed_before_sql_generation(
    monkeypatch: pytest.MonkeyPatch,
    parsing_raises: bool,
) -> None:
    parsing_mock = Mock()
    if parsing_raises:
        parsing_mock.side_effect = RuntimeError("内部解析异常不应公开")
    else:
        parsing_mock.return_value = AnalyticsQuestionParsingFailed(
            status="failed",
            failure_code=AnalyticsQuestionParsingFailureCode.MODEL_CALL_FAILED,
            raw_output=None,
            model_name=MODEL_NAME,
            safe_message="内部解析安全提示",
        )
    sql_generation_mock = Mock()
    monkeypatch.setattr(
        analytics_question_answering_service,
        "parse_analytics_question",
        parsing_mock,
    )
    monkeypatch.setattr(
        analytics_question_answering_service,
        "generate_sql_candidate",
        sql_generation_mock,
    )

    response = _call_service()

    assert isinstance(response, AnalyticsQuestionFailed)
    assert (
        response.reason_code
        == AnalyticsQuestionFailureReasonCode.QUESTION_PARSING_FAILED
    )
    assert "内部" not in response.message
    sql_generation_mock.assert_not_called()


@pytest.mark.parametrize(
    ("decision", "response_type", "expected_status"),
    [
        (
            ClarifyDecision(
                route="clarify",
                reason_code=ClarifyReasonCode.MISSING_TIME_RANGE,
                clarification_fields=[ClarificationField.COHORT_TIME_RANGE],
            ),
            AnalyticsQuestionClarificationRequired,
            "clarification_required",
        ),
        (
            RefuseDecision(
                route="refuse",
                reason_code=RefuseReasonCode.MEDICAL_JUDGMENT_REQUEST,
            ),
            AnalyticsQuestionRefused,
            "refused",
        ),
    ],
)
def test_terminal_route_stops_before_sql_and_database(
    monkeypatch: pytest.MonkeyPatch,
    decision: ClarifyDecision | RefuseDecision,
    response_type: type[
        AnalyticsQuestionClarificationRequired | AnalyticsQuestionRefused
    ],
    expected_status: str,
) -> None:
    sql_generation_mock = Mock()
    execution_mock = Mock()
    monkeypatch.setattr(
        analytics_question_answering_service,
        "parse_analytics_question",
        Mock(return_value=_parsing_succeeded(decision)),
    )
    monkeypatch.setattr(
        analytics_question_answering_service,
        "generate_sql_candidate",
        sql_generation_mock,
    )
    monkeypatch.setattr(
        analytics_question_answering_service,
        "execute_validated_query",
        execution_mock,
    )
    session_factory = Mock()

    response = _call_service(session_factory=session_factory)

    assert isinstance(response, response_type)
    assert response.status == expected_status
    sql_generation_mock.assert_not_called()
    execution_mock.assert_not_called()
    session_factory.assert_not_called()


def test_query_success_runs_validated_chain_and_returns_u9_answer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sql_candidate = SqlGenerationCandidate(
        raw_sql=RAW_SQL,
        model_name=MODEL_NAME,
    )
    validation = SqlValidationAccepted(
        status="accepted",
        query=ValidatedSqlQuery(sql=RAW_SQL),
    )
    generation_mock = Mock(return_value=sql_candidate)
    validation_mock = Mock(return_value=validation)
    execution_mock = Mock(return_value=QUERY_EXECUTION_SUCCEEDED)
    monkeypatch.setattr(
        analytics_question_answering_service,
        "parse_analytics_question",
        Mock(return_value=_parsing_succeeded(QUERY_DECISION)),
    )
    monkeypatch.setattr(
        analytics_question_answering_service,
        "generate_sql_candidate",
        generation_mock,
    )
    monkeypatch.setattr(
        analytics_question_answering_service,
        "validate_sql_candidate",
        validation_mock,
    )
    monkeypatch.setattr(
        analytics_question_answering_service,
        "execute_validated_query",
        execution_mock,
    )
    session_factory = Mock()

    response = _call_service(session_factory=session_factory)

    assert response.status == "answered"
    assert response.result.rows == ({"new_lead_count": 6},)
    assert "新增线索6条" in response.summary
    assert "raw_sql" not in response.model_dump()
    generation_mock.assert_called_once()
    generation_call = generation_mock.call_args.kwargs
    assert generation_call["intent"] == QUERY_INTENT
    assert generation_call["model_name"] == MODEL_NAME
    validation_mock.assert_called_once_with(raw_sql=RAW_SQL)
    execution_mock.assert_called_once_with(
        query=validation.query,
        session_factory=session_factory,
    )


def test_sql_generation_exception_stops_before_validation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    validation_mock = Mock()
    monkeypatch.setattr(
        analytics_question_answering_service,
        "parse_analytics_question",
        Mock(return_value=_parsing_succeeded(QUERY_DECISION)),
    )
    monkeypatch.setattr(
        analytics_question_answering_service,
        "generate_sql_candidate",
        Mock(side_effect=RuntimeError("内部模型异常")),
    )
    monkeypatch.setattr(
        analytics_question_answering_service,
        "validate_sql_candidate",
        validation_mock,
    )

    response = _call_service()

    assert (
        response.reason_code
        == AnalyticsQuestionFailureReasonCode.SQL_GENERATION_FAILED
    )
    validation_mock.assert_not_called()


@pytest.mark.parametrize("validation_raises", [False, True])
def test_sql_validation_failure_stops_before_reader(
    monkeypatch: pytest.MonkeyPatch,
    validation_raises: bool,
) -> None:
    validation_mock = Mock()
    if validation_raises:
        validation_mock.side_effect = RuntimeError("内部校验异常")
    else:
        validation_mock.return_value = SqlValidationRejected(
            status="rejected",
            reason_code=SqlValidationReasonCode.DISALLOWED_OBJECT,
        )
    execution_mock = Mock()
    monkeypatch.setattr(
        analytics_question_answering_service,
        "parse_analytics_question",
        Mock(return_value=_parsing_succeeded(QUERY_DECISION)),
    )
    monkeypatch.setattr(
        analytics_question_answering_service,
        "generate_sql_candidate",
        Mock(
            return_value=SqlGenerationCandidate(
                raw_sql=RAW_SQL,
                model_name=MODEL_NAME,
            )
        ),
    )
    monkeypatch.setattr(
        analytics_question_answering_service,
        "validate_sql_candidate",
        validation_mock,
    )
    monkeypatch.setattr(
        analytics_question_answering_service,
        "execute_validated_query",
        execution_mock,
    )
    session_factory = Mock()

    response = _call_service(session_factory=session_factory)

    assert (
        response.reason_code
        == AnalyticsQuestionFailureReasonCode.SQL_VALIDATION_FAILED
    )
    execution_mock.assert_not_called()
    session_factory.assert_not_called()


@pytest.mark.parametrize("execution_raises", [False, True])
def test_query_execution_failure_maps_to_public_failure(
    monkeypatch: pytest.MonkeyPatch,
    execution_raises: bool,
) -> None:
    validation = SqlValidationAccepted(
        status="accepted",
        query=ValidatedSqlQuery(sql=RAW_SQL),
    )
    execution_mock = Mock()
    if execution_raises:
        execution_mock.side_effect = RuntimeError("内部数据库异常")
    else:
        execution_mock.return_value = AnalyticsQueryExecutionFailed(
            status="failed",
            reason_code=AnalyticsQueryExecutionReasonCode.DATABASE_UNAVAILABLE,
        )
    monkeypatch.setattr(
        analytics_question_answering_service,
        "parse_analytics_question",
        Mock(return_value=_parsing_succeeded(QUERY_DECISION)),
    )
    monkeypatch.setattr(
        analytics_question_answering_service,
        "generate_sql_candidate",
        Mock(
            return_value=SqlGenerationCandidate(
                raw_sql=RAW_SQL,
                model_name=MODEL_NAME,
            )
        ),
    )
    monkeypatch.setattr(
        analytics_question_answering_service,
        "validate_sql_candidate",
        Mock(return_value=validation),
    )
    monkeypatch.setattr(
        analytics_question_answering_service,
        "execute_validated_query",
        execution_mock,
    )

    response = _call_service(session_factory=Mock())

    assert (
        response.reason_code
        == AnalyticsQuestionFailureReasonCode.QUERY_EXECUTION_FAILED
    )


@pytest.mark.parametrize("answer_raises", [False, True])
def test_answer_building_failure_maps_to_public_failure(
    monkeypatch: pytest.MonkeyPatch,
    answer_raises: bool,
) -> None:
    validation = SqlValidationAccepted(
        status="accepted",
        query=ValidatedSqlQuery(sql=RAW_SQL),
    )
    answer_mock = Mock()
    if answer_raises:
        answer_mock.side_effect = RuntimeError("内部回答异常")
    else:
        answer_mock.return_value = AnalyticsAnswerFailed(
            status="failed",
            reason_code=AnalyticsAnswerFailureReasonCode.RESULT_SHAPE_MISMATCH,
            message="内部回答失败消息",
            request_at=REQUEST_AT,
            query_intent=QUERY_INTENT,
        )
    monkeypatch.setattr(
        analytics_question_answering_service,
        "parse_analytics_question",
        Mock(return_value=_parsing_succeeded(QUERY_DECISION)),
    )
    monkeypatch.setattr(
        analytics_question_answering_service,
        "generate_sql_candidate",
        Mock(
            return_value=SqlGenerationCandidate(
                raw_sql=RAW_SQL,
                model_name=MODEL_NAME,
            )
        ),
    )
    monkeypatch.setattr(
        analytics_question_answering_service,
        "validate_sql_candidate",
        Mock(return_value=validation),
    )
    monkeypatch.setattr(
        analytics_question_answering_service,
        "execute_validated_query",
        Mock(return_value=QUERY_EXECUTION_SUCCEEDED),
    )
    monkeypatch.setattr(
        analytics_question_answering_service,
        "build_analytics_answer",
        answer_mock,
    )

    response = _call_service(session_factory=Mock())

    assert (
        response.reason_code
        == AnalyticsQuestionFailureReasonCode.ANSWER_BUILDING_FAILED
    )
    assert "内部" not in response.message
