from datetime import datetime

import pytest
from pydantic import TypeAdapter, ValidationError

from app.schemas.analytics_query import (
    ClarifyDecision,
    GroupByDimension,
    Metric,
    QueryDecision,
    QueryIntent,
    RefuseDecision,
    RouteDecision,
    TargetStage,
)

COHORT_START_AT = "2026-07-01T00:00:00+08:00"
COHORT_END_AT = "2026-08-01T00:00:00+08:00"
OBSERVATION_END_AT = "2026-09-01T00:00:00+08:00"
ROUTE_ADAPTER = TypeAdapter(RouteDecision)


def valid_intent_payload(**overrides: object) -> dict[str, object]:
    """构造一份可按案例覆盖字段的基础合法查询意图。"""
    payload: dict[str, object] = {
        "metric": "new_lead_count",
        "cohort_start_at": COHORT_START_AT,
        "cohort_end_at": COHORT_END_AT,
    }
    payload.update(overrides)
    return payload


@pytest.mark.parametrize(
    "route_decision, expected_type",
    [
        pytest.param(
            {
                "route": "query",
                "intent": valid_intent_payload(),
            },
            QueryDecision,
            id="query_decision",
        ),
        pytest.param(
            {
                "route": "clarify",
                "reason_code": "missing_metric",
                "clarification_fields": ["metric"],
            },
            ClarifyDecision,
            id="clarify_decision",
        ),
        pytest.param(
            {
                "route": "refuse",
                "reason_code": "sensitive_detail_request",
            },
            RefuseDecision,
            id="refuse_decision",
        ),
    ],
)
def test_routes_resolved_into_correct_model(
    route_decision: dict[str, object],
    expected_type: type,
) -> None:
    """三种原始路由输入均能解析成正确的具体模型。"""
    result = ROUTE_ADAPTER.validate_python(route_decision)

    assert isinstance(result, expected_type)


@pytest.mark.parametrize(
    "route_decision",
    [
        pytest.param(
            {"intent": valid_intent_payload()},
            id="missing_route_query_decision",
        ),
        pytest.param(
            {
                "reason_code": "missing_metric",
                "clarification_fields": ["metric"],
            },
            id="missing_route_clarify_decision",
        ),
        pytest.param(
            {"reason_code": "sensitive_detail_request"},
            id="missing_route_refuse_decision",
        ),
    ],
)
def test_discriminated_union_rejects_missing_discriminator(
    route_decision: dict[str, object],
) -> None:
    """判别联合拒绝缺少 route 标签的原始输入。"""
    with pytest.raises(ValidationError) as exc_info:
        ROUTE_ADAPTER.validate_python(route_decision)

    assert exc_info.value.errors()[0]["type"] == "union_tag_not_found"


@pytest.mark.parametrize(
    "route_decision",
    [
        pytest.param(
            {
                "route": "unknown",
                "intent": valid_intent_payload(),
            },
            id="unknown_route_query_decision",
        ),
        pytest.param(
            {
                "route": "unknown",
                "reason_code": "missing_metric",
                "clarification_fields": ["metric"],
            },
            id="unknown_route_clarify_decision",
        ),
        pytest.param(
            {
                "route": "unknown",
                "reason_code": "sensitive_detail_request",
            },
            id="unknown_route_refuse_decision",
        ),
    ],
)
def test_discriminated_union_rejects_unknown_discriminator(
    route_decision: dict[str, object],
) -> None:
    """判别联合拒绝未知 route 标签的原始输入。"""
    with pytest.raises(ValidationError) as exc_info:
        ROUTE_ADAPTER.validate_python(route_decision)

    assert exc_info.value.errors()[0]["type"] == "union_tag_invalid"


def test_query_intent_accepts_normal_new_lead_count() -> None:
    """新增线索数允许只携带基础批次时间。"""
    intent = QueryIntent.model_validate(valid_intent_payload())

    assert intent.metric == Metric.NEW_LEAD_COUNT
    assert intent.observation_end_at is None
    assert intent.target_stage is None
    assert intent.group_by is None
    assert intent.ranking is None


def test_query_intent_accepts_conversion_with_observation_end() -> None:
    """加企微转化率允许携带不早于批次结束的观察时点。"""
    intent = QueryIntent.model_validate(
        valid_intent_payload(
            metric="wechat_added_conversion_rate",
            observation_end_at=OBSERVATION_END_AT,
        )
    )

    assert intent.metric == Metric.WECHAT_ADDED_CONVERSION_RATE
    assert intent.observation_end_at == datetime.fromisoformat(OBSERVATION_END_AT)
    assert intent.target_stage is None


def test_query_intent_accepts_duration_with_target_stage() -> None:
    """首次推进用时允许携带明确的目标阶段。"""
    intent = QueryIntent.model_validate(
        valid_intent_payload(
            metric="first_stage_reach_duration",
            target_stage="wechat_added",
        )
    )

    assert intent.metric == Metric.FIRST_STAGE_REACH_DURATION
    assert intent.target_stage == TargetStage.WECHAT_ADDED
    assert intent.observation_end_at is None


def test_query_intent_accepts_group_without_ranking() -> None:
    """查询意图允许只分组而不排名。"""
    intent = QueryIntent.model_validate(
        valid_intent_payload(group_by="source_platform")
    )

    assert intent.group_by == GroupByDimension.SOURCE_PLATFORM
    assert intent.ranking is None


@pytest.mark.parametrize(
    "intent_payload, expected_message",
    [
        pytest.param(
            valid_intent_payload(cohort_start_at=COHORT_END_AT),
            "批次开始时间必须早于批次结束时间",
            id="empty_cohort_range",
        ),
        pytest.param(
            valid_intent_payload(metric="first_stage_reach_duration"),
            "首次阶段推进用时必须指定目标阶段",
            id="duration_without_target_stage",
        ),
        pytest.param(
            valid_intent_payload(target_stage="wechat_added"),
            "当前指标不允许设置目标阶段",
            id="other_metric_with_target_stage",
        ),
        pytest.param(
            valid_intent_payload(observation_end_at=OBSERVATION_END_AT),
            "当前指标不允许设置观察截止时点",
            id="snapshot_metric_with_observation_end",
        ),
        pytest.param(
            valid_intent_payload(
                metric="wechat_added_conversion_rate",
                observation_end_at="2026-07-31T23:59:59+08:00",
            ),
            "观察截止时点不得早于批次结束时间",
            id="observation_end_before_cohort_end",
        ),
        pytest.param(
            valid_intent_payload(
                ranking={"direction": "desc", "limit": 3},
            ),
            "排名必须指定分组维度",
            id="ranking_without_group",
        ),
        pytest.param(
            valid_intent_payload(
                metric="current_stage_distribution",
                group_by="source_platform",
                ranking={"direction": "desc", "limit": 3},
            ),
            "当前指标有多个候选排序值，第一版不支持排名",
            id="stage_distribution_with_ranking",
        ),
        pytest.param(
            valid_intent_payload(
                metric="professional_follow_up_summary",
                group_by="source_platform",
                ranking={"direction": "desc", "limit": 3},
            ),
            "当前指标有多个候选排序值，第一版不支持排名",
            id="professional_follow_up_with_ranking",
        ),
    ],
)
def test_query_intent_rejects_invalid_combination(
    intent_payload: dict[str, object],
    expected_message: str,
) -> None:
    """单字段合法但整体无意义的查询意图必须被拒绝。"""
    with pytest.raises(ValidationError, match=expected_message):
        QueryIntent.model_validate(intent_payload)


@pytest.mark.parametrize(
    "model_type, payload",
    [
        pytest.param(
            QueryIntent,
            valid_intent_payload(metric="unknown_metric"),
            id="unknown_metric",
        ),
        pytest.param(
            QueryIntent,
            valid_intent_payload(cohort_start_at="2026-07-01T00:00:00"),
            id="timezone_naive_cohort_start",
        ),
        pytest.param(
            QueryIntent,
            valid_intent_payload(
                group_by="source_platform",
                ranking={"direction": "desc", "limit": 0},
            ),
            id="ranking_limit_below_minimum",
        ),
        pytest.param(
            QueryIntent,
            valid_intent_payload(
                group_by="source_platform",
                ranking={"direction": "desc", "limit": 11},
            ),
            id="ranking_limit_above_maximum",
        ),
        pytest.param(
            QueryIntent,
            valid_intent_payload(unexpected_field="unexpected"),
            id="unexpected_field",
        ),
        pytest.param(
            ClarifyDecision,
            {
                "route": "clarify",
                "reason_code": "missing_metric",
                "clarification_fields": [],
            },
            id="empty_clarification_fields",
        ),
    ],
)
def test_base_field_contract_rejects_invalid_input(
    model_type: type,
    payload: dict[str, object],
) -> None:
    """非法枚举、时间、范围和额外字段不能通过基础合同。"""
    with pytest.raises(ValidationError) as exc_info:
        model_type.model_validate(payload)

    assert exc_info.value.error_count() == 1
