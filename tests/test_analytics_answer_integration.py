"""通过真实 reader 验证 U6 至 U9 的完整智能问数内部链路。"""

import os
from datetime import datetime

import pytest

from analytics_sql_test_cases import U6_FROZEN_SQL_CANDIDATES
from app.schemas.analytics_answer import (
    AnalyticsAnswerApplicability,
    AnalyticsAnswerSucceeded,
    AnalyticsSafeDataSource,
)
from app.schemas.analytics_query import (
    GroupByDimension,
    Metric,
    QueryIntent,
    TargetStage,
)
from app.schemas.analytics_sql_validation import SqlValidationAccepted
from app.services.analytics_answer_service import build_analytics_answer
from app.services.analytics_query_execution_service import execute_validated_query
from app.services.analytics_sql_validation_service import validate_sql_candidate


READER_CONFIGURED = bool(os.getenv("ANALYTICS_READER_DATABASE_URL"))
pytestmark = pytest.mark.skipif(
    not READER_CONFIGURED,
    reason="未配置 ANALYTICS_READER_DATABASE_URL，跳过 reader 集成测试",
)

COHORT_START_AT = datetime.fromisoformat("2026-07-01T00:00:00+08:00")
COHORT_END_AT = datetime.fromisoformat("2026-08-01T00:00:00+08:00")
OBSERVATION_END_AT = datetime.fromisoformat("2026-09-01T00:00:00+08:00")
REQUEST_AT = datetime.fromisoformat("2026-09-01T10:00:00+08:00")


def _intent(
    metric: Metric,
    *,
    observation_end_at: datetime | None = None,
    target_stage: TargetStage | None = None,
    group_by: GroupByDimension | None = None,
    ranking: dict[str, object] | None = None,
    filters: dict[str, object] | None = None,
) -> QueryIntent:
    """构造与 U6 冻结候选一一对应的已验证查询意图。"""
    return QueryIntent(
        metric=metric,
        cohort_start_at=COHORT_START_AT,
        cohort_end_at=COHORT_END_AT,
        observation_end_at=observation_end_at,
        target_stage=target_stage,
        group_by=group_by,
        ranking=ranking,
        filters=filters,
    )


ANSWER_CASES = {
    "new_lead_count": (
        _intent(Metric.NEW_LEAD_COUNT),
        "新增线索数",
        "新增线索6条",
        (AnalyticsSafeDataSource.LEADS,),
    ),
    "current_stage_distribution": (
        _intent(Metric.CURRENT_STAGE_DISTRIBUTION),
        "当前阶段分布",
        "一级线索2条、已引导企微0条、已添加企微2条、深度咨询2条",
        (AnalyticsSafeDataSource.LEADS,),
    ),
    "professional_follow_up_summary": (
        _intent(Metric.PROFESSIONAL_FOLLOW_UP_SUMMARY),
        "专业复核数量与比例",
        "需要专业复核2条、专业复核比例33.33%",
        (AnalyticsSafeDataSource.LEADS,),
    ),
    "wechat_added_conversion_rate": (
        _intent(
            Metric.WECHAT_ADDED_CONVERSION_RATE,
            observation_end_at=OBSERVATION_END_AT,
        ),
        "加企微转化率",
        "已添加企微3条、转化率50%",
        (
            AnalyticsSafeDataSource.LEADS,
            AnalyticsSafeDataSource.LEAD_STAGE_EVENTS,
        ),
    ),
    "deep_consultation_conversion_rate": (
        _intent(
            Metric.DEEP_CONSULTATION_CONVERSION_RATE,
            observation_end_at=OBSERVATION_END_AT,
        ),
        "深度咨询转化率",
        "已进入深度咨询2条、转化率33.33%",
        (
            AnalyticsSafeDataSource.LEADS,
            AnalyticsSafeDataSource.LEAD_STAGE_EVENTS,
        ),
    ),
    "first_wechat_added_duration": (
        _intent(
            Metric.FIRST_STAGE_REACH_DURATION,
            observation_end_at=OBSERVATION_END_AT,
            target_stage=TargetStage.WECHAT_ADDED,
        ),
        "首次加企微推进用时",
        "有效样本3条、中位推进用时2天",
        (
            AnalyticsSafeDataSource.LEADS,
            AnalyticsSafeDataSource.LEAD_STAGE_EVENTS,
        ),
    ),
    "first_deep_consultation_duration": (
        _intent(
            Metric.FIRST_STAGE_REACH_DURATION,
            observation_end_at=OBSERVATION_END_AT,
            target_stage=TargetStage.DEEP_CONSULTATION,
        ),
        "首次深度咨询推进用时",
        "有效样本2条、中位推进用时3天12小时",
        (
            AnalyticsSafeDataSource.LEADS,
            AnalyticsSafeDataSource.LEAD_STAGE_EVENTS,
        ),
    ),
    "new_lead_count_by_content_top3": (
        _intent(
            Metric.NEW_LEAD_COUNT,
            group_by=GroupByDimension.SOURCE_CONTENT,
            ranking={"direction": "desc", "limit": 3},
            filters={"source_platform": "xiaohongshu"},
        ),
        "新增线索数",
        "按来源内容分组并按新增线索数降序返回2项",
        (
            AnalyticsSafeDataSource.LEADS,
            AnalyticsSafeDataSource.PUBLISHED_CONTENTS,
        ),
    ),
}


@pytest.mark.parametrize(
    "case_id, intent, expected_name, summary_fragment, expected_sources",
    (
        pytest.param(
            case_id,
            *case,
            id=case_id,
        )
        for case_id, case in ANSWER_CASES.items()
    ),
)
def test_u6_to_u9_real_reader_chain_builds_verified_answer(
    case_id: str,
    intent: QueryIntent,
    expected_name: str,
    summary_fragment: str,
    expected_sources: tuple[AnalyticsSafeDataSource, ...],
) -> None:
    """八条冻结候选经 U7、U8 后均形成符合 U3 事实的 U9 回答。"""
    validation = validate_sql_candidate(U6_FROZEN_SQL_CANDIDATES[case_id])
    assert isinstance(validation, SqlValidationAccepted)

    execution = execute_validated_query(validation.query)
    answer = build_analytics_answer(intent, execution, REQUEST_AT)

    assert isinstance(answer, AnalyticsAnswerSucceeded)
    assert answer.applicability == AnalyticsAnswerApplicability.APPLICABLE
    assert answer.metric_name == expected_name
    assert summary_fragment in answer.summary
    assert tuple(source.safe_object for source in answer.data_sources) == (
        expected_sources
    )
