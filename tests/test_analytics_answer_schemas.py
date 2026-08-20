from datetime import datetime

import pytest
from pydantic import TypeAdapter, ValidationError

from app.schemas.analytics_answer import (
    AnalyticsAnswerApplicability,
    AnalyticsAnswerDataSource,
    AnalyticsAnswerDecision,
    AnalyticsAnswerFailed,
    AnalyticsAnswerFailureReasonCode,
    AnalyticsAnswerSucceeded,
    AnalyticsSafeDataSource,
)
from app.schemas.analytics_query import Metric, QueryIntent
from app.schemas.analytics_query_execution import (
    AnalyticsQueryExecutionReasonCode,
    AnalyticsQueryResult,
)

REQUEST_AT = datetime.fromisoformat("2026-08-19T10:00:00+08:00")
COHORT_START_AT = datetime.fromisoformat("2026-07-01T00:00:00+08:00")
COHORT_END_AT = datetime.fromisoformat("2026-08-01T00:00:00+08:00")
ANSWER_DECISION_ADAPTER = TypeAdapter(AnalyticsAnswerDecision)


def new_lead_count_intent() -> QueryIntent:
    """构造新增线索数回答使用的基础查询意图。"""
    return QueryIntent(
        metric=Metric.NEW_LEAD_COUNT,
        cohort_start_at=COHORT_START_AT,
        cohort_end_at=COHORT_END_AT,
    )


def new_lead_count_result() -> AnalyticsQueryResult:
    """构造新增线索数回答使用的基础查询结果。"""
    return AnalyticsQueryResult(
        columns=("total_count",),
        rows=({"total_count": 6},),
        row_count=1,
    )


def answer_source(
    safe_object: AnalyticsSafeDataSource = AnalyticsSafeDataSource.LEADS,
) -> AnalyticsAnswerDataSource:
    """根据安全对象构造面向用户的数据来源。"""
    display_names = {
        AnalyticsSafeDataSource.PUBLISHED_CONTENTS: "已发布内容安全分析视图",
        AnalyticsSafeDataSource.LEADS: "线索安全分析视图",
        AnalyticsSafeDataSource.LEAD_STAGE_EVENTS: "阶段事件安全分析视图",
    }
    return AnalyticsAnswerDataSource(
        safe_object=safe_object,
        display_name=display_names[safe_object],
    )


def succeeded_answer_payload(**overrides: object) -> dict[str, object]:
    """构造一份可按案例覆盖字段的基础成功回答。"""
    payload: dict[str, object] = {
        "status": "answered",
        "applicability": AnalyticsAnswerApplicability.APPLICABLE,
        "request_at": REQUEST_AT,
        "query_intent": new_lead_count_intent(),
        "metric_name": "新增线索数",
        "metric_definition": "统计批次时间范围内创建的线索数量。",
        "summary": "2026 年 7 月新增线索数为 6 条。",
        "result": new_lead_count_result(),
        "data_sources": (answer_source(),),
        "notices": (),
    }
    payload.update(overrides)
    return payload


def test_succeeded_answer_preserves_verified_result_and_context() -> None:
    """成功回答保留适用性、查询上下文、原始结果、来源和提示。"""
    answer = AnalyticsAnswerSucceeded.model_validate(
        succeeded_answer_payload(
            data_sources=(
                answer_source(),
                answer_source(AnalyticsSafeDataSource.LEAD_STAGE_EVENTS),
            ),
            notices=("该结果按线索建档时间统计。",),
        )
    )

    assert answer.applicability is AnalyticsAnswerApplicability.APPLICABLE
    assert answer.query_intent.metric is Metric.NEW_LEAD_COUNT
    assert answer.result.rows == ({"total_count": 6},)
    assert len(answer.data_sources) == 2
    assert answer.notices == ("该结果按线索建档时间统计。",)


@pytest.mark.parametrize(
    "field_name",
    ("metric_name", "metric_definition", "summary"),
)
def test_succeeded_answer_rejects_blank_required_text(field_name: str) -> None:
    """成功回答拒绝缺少业务名称、口径或摘要的文本。"""
    with pytest.raises(ValidationError, match="都不能为空字符串或纯空白"):
        AnalyticsAnswerSucceeded.model_validate(
            succeeded_answer_payload(**{field_name: "  "})
        )


@pytest.mark.parametrize(
    "data_sources, expected_message",
    (
        pytest.param((), "at least 1 item", id="empty"),
        pytest.param(
            (answer_source(), answer_source()),
            "不能包含重复的安全数据对象",
            id="duplicate_safe_object",
        ),
    ),
)
def test_succeeded_answer_rejects_invalid_data_sources(
    data_sources: tuple[AnalyticsAnswerDataSource, ...],
    expected_message: str,
) -> None:
    """成功回答至少引用一个安全对象且不能重复引用同一对象。"""
    with pytest.raises(ValidationError, match=expected_message):
        AnalyticsAnswerSucceeded.model_validate(
            succeeded_answer_payload(data_sources=data_sources)
        )


def test_data_source_rejects_blank_display_name() -> None:
    """数据来源拒绝无法向用户展示的空白名称。"""
    with pytest.raises(ValidationError, match="display_name 不能为空字符串或纯空白"):
        AnalyticsAnswerDataSource(
            safe_object=AnalyticsSafeDataSource.LEADS,
            display_name="  ",
        )


@pytest.mark.parametrize(
    "notices",
    (
        pytest.param((" ",), id="blank"),
        pytest.param(("累计观察结果。", " 累计观察结果。 "), id="duplicate"),
    ),
)
def test_succeeded_answer_rejects_invalid_notices(
    notices: tuple[str, ...],
) -> None:
    """提示信息拒绝空白内容和忽略首尾空格后的重复内容。"""
    with pytest.raises(ValidationError):
        AnalyticsAnswerSucceeded.model_validate(
            succeeded_answer_payload(notices=notices)
        )


@pytest.mark.parametrize(
    "reason_code, execution_reason_code",
    (
        pytest.param(
            AnalyticsAnswerFailureReasonCode.EXECUTION_FAILED,
            AnalyticsQueryExecutionReasonCode.QUERY_TIMEOUT,
            id="execution_failed",
        ),
        pytest.param(
            AnalyticsAnswerFailureReasonCode.RESULT_SHAPE_MISMATCH,
            None,
            id="shape_mismatch",
        ),
        pytest.param(
            AnalyticsAnswerFailureReasonCode.RESULT_VALUE_INCONSISTENT,
            None,
            id="value_inconsistent",
        ),
    ),
)
def test_failed_answer_accepts_valid_reason_combination(
    reason_code: AnalyticsAnswerFailureReasonCode,
    execution_reason_code: AnalyticsQueryExecutionReasonCode | None,
) -> None:
    """失败回答接受三类失败原因各自允许的执行原因组合。"""
    answer = AnalyticsAnswerFailed(
        status="failed",
        reason_code=reason_code,
        message="本次未能形成可靠的数据回答。",
        request_at=REQUEST_AT,
        query_intent=new_lead_count_intent(),
        execution_reason_code=execution_reason_code,
    )

    assert answer.reason_code is reason_code
    assert answer.execution_reason_code is execution_reason_code


@pytest.mark.parametrize(
    "reason_code, execution_reason_code, expected_message",
    (
        pytest.param(
            AnalyticsAnswerFailureReasonCode.EXECUTION_FAILED,
            None,
            "execution_reason_code 必须存在",
            id="missing_execution_reason",
        ),
        pytest.param(
            AnalyticsAnswerFailureReasonCode.RESULT_SHAPE_MISMATCH,
            AnalyticsQueryExecutionReasonCode.INVALID_RESULT_SHAPE,
            "execution_reason_code 必须为 None",
            id="unexpected_execution_reason",
        ),
    ),
)
def test_failed_answer_rejects_invalid_reason_combination(
    reason_code: AnalyticsAnswerFailureReasonCode,
    execution_reason_code: AnalyticsQueryExecutionReasonCode | None,
    expected_message: str,
) -> None:
    """失败回答拒绝 U9 原因与 U8 执行原因不自洽的组合。"""
    with pytest.raises(ValidationError, match=expected_message):
        AnalyticsAnswerFailed(
            status="failed",
            reason_code=reason_code,
            message="本次未能形成可靠的数据回答。",
            request_at=REQUEST_AT,
            query_intent=new_lead_count_intent(),
            execution_reason_code=execution_reason_code,
        )


@pytest.mark.parametrize(
    "decision, expected_type",
    (
        pytest.param(
            succeeded_answer_payload(),
            AnalyticsAnswerSucceeded,
            id="answered",
        ),
        pytest.param(
            {
                "status": "failed",
                "reason_code": "execution_failed",
                "message": "查询执行超时，未形成数据回答。",
                "request_at": REQUEST_AT,
                "query_intent": new_lead_count_intent(),
                "execution_reason_code": "query_timeout",
            },
            AnalyticsAnswerFailed,
            id="failed",
        ),
    ),
)
def test_answer_decision_uses_status_discriminator(
    decision: dict[str, object],
    expected_type: type,
) -> None:
    """回答决策按 status 鉴别成功和失败合同。"""
    answer = ANSWER_DECISION_ADAPTER.validate_python(decision)

    assert isinstance(answer, expected_type)


@pytest.mark.parametrize("status", (None, "unknown"))
def test_answer_decision_rejects_missing_or_unknown_status(
    status: str | None,
) -> None:
    """回答决策拒绝缺失或未知的 status 鉴别值。"""
    payload = succeeded_answer_payload()
    if status is None:
        payload.pop("status")
    else:
        payload["status"] = status

    with pytest.raises(ValidationError):
        ANSWER_DECISION_ADAPTER.validate_python(payload)
