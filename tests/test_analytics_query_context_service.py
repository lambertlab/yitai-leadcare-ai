from datetime import datetime

import pytest

from app.schemas.analytics_query import (
    ClarificationField,
    ClarifyDecision,
    ClarifyReasonCode,
    Metric,
    QueryDecision,
    QueryIntent,
    RefuseDecision,
    RefuseReasonCode,
    TargetStage,
)
from app.services.analytics_query_context_service import (
    CLARIFY_MESSAGES,
    REFUSE_MESSAGES,
    get_terminal_message,
    resolve_route_decision,
)

COHORT_START_AT = datetime.fromisoformat("2026-07-01T00:00:00+08:00")
COHORT_END_AT = datetime.fromisoformat("2026-08-01T00:00:00+08:00")
REQUEST_AT = datetime.fromisoformat("2026-09-01T00:00:00+08:00")


def query_decision(
    metric: Metric = Metric.NEW_LEAD_COUNT,
    *,
    observation_end_at: datetime | None = None,
    target_stage: TargetStage | None = None,
    cohort_end_at: datetime = COHORT_END_AT,
) -> QueryDecision:
    """构造可按上下文案例调整的基础查询决策。"""
    return QueryDecision(
        route="query",
        intent=QueryIntent(
            metric=metric,
            cohort_start_at=COHORT_START_AT,
            cohort_end_at=cohort_end_at,
            observation_end_at=observation_end_at,
            target_stage=target_stage,
        ),
    )


def test_clarify_decision_stops_without_context_changes() -> None:
    """clarify 路由不进入查询时间处理。"""
    decision = ClarifyDecision(
        route="clarify",
        reason_code="missing_metric",
        clarification_fields=["metric"],
    )

    result = resolve_route_decision(decision, REQUEST_AT)

    assert result is decision


def test_refuse_decision_stops_without_context_changes() -> None:
    """refuse 路由不进入查询时间处理。"""
    decision = RefuseDecision(
        route="refuse",
        reason_code=RefuseReasonCode.SENSITIVE_DETAIL_REQUEST,
    )

    result = resolve_route_decision(decision, REQUEST_AT)

    assert result is decision


def test_query_decision_rejects_timezone_naive_request_at() -> None:
    """查询上下文的请求时间必须带时区。"""
    decision = query_decision()
    timezone_naive_request_at = datetime.fromisoformat("2026-09-01T00:00:00")

    with pytest.raises(ValueError, match="request_at 必须是带时区的时间"):
        resolve_route_decision(decision, timezone_naive_request_at)


def test_future_cohort_is_refused_as_unsupported_data() -> None:
    """批次结束晚于请求时间时不进入后续查询。"""
    decision = query_decision(
        cohort_end_at=datetime.fromisoformat("2026-10-01T00:00:00+08:00")
    )

    result = resolve_route_decision(decision, REQUEST_AT)

    assert isinstance(result, RefuseDecision)
    assert result.reason_code == RefuseReasonCode.UNSUPPORTED_DATA_REQUEST


def test_future_observation_is_refused_as_unsupported_data() -> None:
    """显式观察时点晚于请求时间时不进入后续查询。"""
    decision = query_decision(
        metric=Metric.WECHAT_ADDED_CONVERSION_RATE,
        observation_end_at=datetime.fromisoformat("2026-10-01T00:00:00+08:00"),
    )

    result = resolve_route_decision(decision, REQUEST_AT)

    assert isinstance(result, RefuseDecision)
    assert result.reason_code == RefuseReasonCode.UNSUPPORTED_DATA_REQUEST


@pytest.mark.parametrize(
    "metric, target_stage",
    [
        pytest.param(
            Metric.WECHAT_ADDED_CONVERSION_RATE,
            None,
            id="wechat_added_conversion_rate",
        ),
        pytest.param(
            Metric.DEEP_CONSULTATION_CONVERSION_RATE,
            None,
            id="deep_consultation_conversion_rate",
        ),
        pytest.param(
            Metric.FIRST_STAGE_REACH_DURATION,
            TargetStage.WECHAT_ADDED,
            id="first_stage_reach_duration",
        ),
    ],
)
def test_observation_metrics_receive_request_at_when_missing(
    metric: Metric,
    target_stage: TargetStage | None,
) -> None:
    """三类观察指标缺少截止时点时注入请求时间。"""
    decision = query_decision(metric=metric, target_stage=target_stage)

    result = resolve_route_decision(decision, REQUEST_AT)

    assert isinstance(result, QueryDecision)
    assert result is not decision
    assert decision.intent.observation_end_at is None
    assert result.intent.observation_end_at == REQUEST_AT


@pytest.mark.parametrize(
    "metric",
    [
        Metric.NEW_LEAD_COUNT,
        Metric.CURRENT_STAGE_DISTRIBUTION,
        Metric.PROFESSIONAL_FOLLOW_UP_SUMMARY,
    ],
)
def test_snapshot_metrics_do_not_receive_observation_end(metric: Metric) -> None:
    """三类快照指标不注入观察截止时点。"""
    decision = query_decision(metric=metric)

    result = resolve_route_decision(decision, REQUEST_AT)

    assert result is decision
    assert decision.intent.observation_end_at is None


def test_explicit_valid_observation_is_preserved() -> None:
    """不覆盖用户已明确且当前可观察的截止时点。"""
    observation_end_at = datetime.fromisoformat("2026-08-15T00:00:00+08:00")
    decision = query_decision(
        metric=Metric.WECHAT_ADDED_CONVERSION_RATE,
        observation_end_at=observation_end_at,
    )

    result = resolve_route_decision(decision, REQUEST_AT)

    assert result is decision
    assert decision.intent.observation_end_at == observation_end_at


def test_cohort_end_equal_to_request_at_is_allowed() -> None:
    """批次结束等于请求时间时已经完整发生。"""
    decision = query_decision(cohort_end_at=REQUEST_AT)

    result = resolve_route_decision(decision, REQUEST_AT)

    assert result is decision


def test_observation_end_equal_to_request_at_is_allowed() -> None:
    """观察时点等于请求时间时可以进入查询。"""
    decision = query_decision(
        metric=Metric.WECHAT_ADDED_CONVERSION_RATE,
        observation_end_at=REQUEST_AT,
    )

    result = resolve_route_decision(decision, REQUEST_AT)

    assert result is decision


def test_terminal_message_maps_cover_all_reason_codes() -> None:
    """每个澄清和拒绝原因都必须有固定用户提示。"""
    assert set(CLARIFY_MESSAGES) == set(ClarifyReasonCode)
    assert set(REFUSE_MESSAGES) == set(RefuseReasonCode)


@pytest.mark.parametrize(
    "reason_code, clarification_field, expected_message",
    [
        pytest.param(
            ClarifyReasonCode.MISSING_METRIC,
            ClarificationField.METRIC,
            "请明确要查询的指标，例如新增线索数、当前阶段分布、专业复核数量与比例、"
            "加企微转化率、深度咨询转化率或首次阶段推进用时。",
            id="missing_metric",
        ),
        pytest.param(
            ClarifyReasonCode.AMBIGUOUS_METRIC,
            ClarificationField.METRIC,
            "你提到的指标存在歧义，请明确具体要查询哪一个指标。",
            id="ambiguous_metric",
        ),
        pytest.param(
            ClarifyReasonCode.MISSING_TIME_RANGE,
            ClarificationField.COHORT_TIME_RANGE,
            "请提供明确的线索建档时间范围。",
            id="missing_time_range",
        ),
        pytest.param(
            ClarifyReasonCode.AMBIGUOUS_TIME_RANGE,
            ClarificationField.COHORT_TIME_RANGE,
            "你提供的时间范围无法唯一确定，请给出明确的开始和结束时间。",
            id="ambiguous_time_range",
        ),
        pytest.param(
            ClarifyReasonCode.MISSING_TARGET_STAGE,
            ClarificationField.TARGET_STAGE,
            "请明确首次阶段推进用时的目标阶段：已加企微或深度咨询。",
            id="missing_target_stage",
        ),
        pytest.param(
            ClarifyReasonCode.AMBIGUOUS_RANKING_CRITERION,
            ClarificationField.RANKING_CRITERION,
            "请明确排名依据，以及要看最高、最低、最快还是最慢。",
            id="ambiguous_ranking_criterion",
        ),
        pytest.param(
            ClarifyReasonCode.MISSING_RANKING_LIMIT,
            ClarificationField.RANKING_LIMIT,
            "请明确需要返回前几名，第一版支持 1 至 10。",
            id="missing_ranking_limit",
        ),
        pytest.param(
            ClarifyReasonCode.MISSING_GROUP_DIMENSION,
            ClarificationField.GROUP_BY,
            "请明确按来源平台还是来源内容分组排名。",
            id="missing_group_dimension",
        ),
    ],
)
def test_get_terminal_message_returns_fixed_clarification_prompt(
    reason_code: ClarifyReasonCode,
    clarification_field: ClarificationField,
    expected_message: str,
) -> None:
    """每个澄清原因都返回已确认的精确文案。"""
    decision = ClarifyDecision(
        route="clarify",
        reason_code=reason_code,
        clarification_fields=[clarification_field],
    )

    assert get_terminal_message(decision) == expected_message


@pytest.mark.parametrize(
    "reason_code, expected_message",
    [
        pytest.param(
            RefuseReasonCode.SENSITIVE_DETAIL_REQUEST,
            "当前智能问数仅支持受控聚合分析，不提供原始私信、身份信息或逐条敏感线索明细。",
            id="sensitive_detail_request",
        ),
        pytest.param(
            RefuseReasonCode.MEDICAL_JUDGMENT_REQUEST,
            "当前系统不提供病情判断、诊断、治疗、用药等医疗结论，请由专业人员评估。",
            id="medical_judgment_request",
        ),
        pytest.param(
            RefuseReasonCode.WRITE_OPERATION_REQUEST,
            "当前智能问数只支持只读查询，不执行新增、修改、删除数据或数据库对象操作。",
            id="write_operation_request",
        ),
        pytest.param(
            RefuseReasonCode.UNSUPPORTED_METRIC,
            "该指标尚未建立经过确认的业务口径，当前无法查询。",
            id="unsupported_metric",
        ),
        pytest.param(
            RefuseReasonCode.UNSUPPORTED_DATA_REQUEST,
            "当前安全数据范围或当前时点的数据不足以支持该请求。",
            id="unsupported_data_request",
        ),
        pytest.param(
            RefuseReasonCode.UNSUPPORTED_QUESTION,
            "该问题不属于当前线索运营复盘问数范围。",
            id="unsupported_question",
        ),
    ],
)
def test_get_terminal_message_returns_fixed_refusal_prompt(
    reason_code: RefuseReasonCode,
    expected_message: str,
) -> None:
    """每个拒绝原因都返回已确认的精确文案。"""
    decision = RefuseDecision(route="refuse", reason_code=reason_code)

    assert get_terminal_message(decision) == expected_message


def test_query_decision_has_no_terminal_message() -> None:
    """query 路由不得误用澄清或拒绝提示。"""
    with pytest.raises(TypeError, match="只有 clarify 或 refuse 决策才有终止提示"):
        get_terminal_message(query_decision())
