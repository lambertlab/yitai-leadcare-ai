"""通过真实 reader 验证 U7 校验结果的受限执行边界。"""

import os
from datetime import datetime, timedelta
from decimal import Decimal

import pytest

from analytics_sql_test_cases import U6_FROZEN_SQL_CANDIDATES
from app.schemas.analytics_query_execution import (
    AnalyticsQueryExecutionFailed,
    AnalyticsQueryExecutionReasonCode,
    AnalyticsQueryExecutionSucceeded,
)
from app.schemas.analytics_sql_validation import (
    SqlValidationAccepted,
    ValidatedSqlQuery,
)
from app.services.analytics_query_execution_service import (
    execute_validated_query,
)
from app.services.analytics_sql_validation_service import (
    validate_sql_candidate,
)


READER_CONFIGURED = bool(os.getenv("ANALYTICS_READER_DATABASE_URL"))
pytestmark = pytest.mark.skipif(
    not READER_CONFIGURED,
    reason="未配置 ANALYTICS_READER_DATABASE_URL，跳过 reader 集成测试",
)

SUCCESS_SQL = "SELECT count(*) AS total_count FROM analytics_safe.leads"
OVERFLOW_SQL = """
SELECT lead_id
FROM analytics_safe.leads
ORDER BY lead_id
"""
TIMEOUT_SQL = """
SELECT count(*) AS expanded_count
FROM analytics_safe.leads AS l1
CROSS JOIN analytics_safe.leads AS l2
CROSS JOIN analytics_safe.leads AS l3
CROSS JOIN analytics_safe.leads AS l4
CROSS JOIN analytics_safe.leads AS l5
CROSS JOIN analytics_safe.leads AS l6
CROSS JOIN analytics_safe.leads AS l7
CROSS JOIN analytics_safe.leads AS l8
"""

U3_GROUND_TRUTH_BY_CASE = {
    "new_lead_count": (
        ("new_lead_count",),
        ({"new_lead_count": 6},),
    ),
    "current_stage_distribution": (
        ("stage", "lead_count"),
        (
            {"stage": "level_one", "lead_count": 2},
            {"stage": "wechat_guided", "lead_count": 0},
            {"stage": "wechat_added", "lead_count": 2},
            {"stage": "deep_consultation", "lead_count": 2},
        ),
    ),
    "professional_follow_up_summary": (
        ("total_count", "review_count", "review_rate"),
        (
            {
                "total_count": 6,
                "review_count": 2,
                "review_rate": Decimal("0.33333333333333333333"),
            },
        ),
    ),
    "wechat_added_conversion_rate": (
        ("total_count", "converted_count", "conversion_rate"),
        (
            {
                "total_count": 6,
                "converted_count": 3,
                "conversion_rate": Decimal("0.50000000000000000000"),
            },
        ),
    ),
    "deep_consultation_conversion_rate": (
        ("total_count", "converted_count", "conversion_rate"),
        (
            {
                "total_count": 6,
                "converted_count": 2,
                "conversion_rate": Decimal("0.33333333333333333333"),
            },
        ),
    ),
    "first_wechat_added_duration": (
        ("total_count", "valid_sample_count", "median_duration"),
        (
            {
                "total_count": 6,
                "valid_sample_count": 3,
                "median_duration": timedelta(days=2),
            },
        ),
    ),
    "first_deep_consultation_duration": (
        ("total_count", "valid_sample_count", "median_duration"),
        (
            {
                "total_count": 6,
                "valid_sample_count": 2,
                "median_duration": timedelta(days=3, hours=12),
            },
        ),
    ),
    "new_lead_count_by_content_top3": (
        (
            "source_content_id",
            "content_name",
            "platform",
            "published_at",
            "new_lead_count",
        ),
        (
            {
                "source_content_id": "content_001",
                "content_name": "日常健康管理经验分享",
                "platform": "xiaohongshu",
                "published_at": datetime.fromisoformat(
                    "2026-06-20T09:00:00+08:00"
                ),
                "new_lead_count": 2,
            },
            {
                "source_content_id": "content_003",
                "content_name": "生活方式管理经验分享",
                "platform": "xiaohongshu",
                "published_at": datetime.fromisoformat(
                    "2026-07-15T12:00:00+08:00"
                ),
                "new_lead_count": 1,
            },
        ),
    ),
}


def _validated_query(sql: str) -> ValidatedSqlQuery:
    """把真实集成测试 SQL 先送过 U7，并只返回已接受的内部合同。"""
    decision = validate_sql_candidate(sql)
    assert isinstance(decision, SqlValidationAccepted)
    return decision.query


def test_real_reader_executes_validated_query_successfully() -> None:
    """真实 reader 应执行已通过 U7 的查询并返回 3/8/21 基线结果。"""
    decision = execute_validated_query(_validated_query(SUCCESS_SQL))

    assert isinstance(decision, AnalyticsQueryExecutionSucceeded)
    assert decision.result.columns == ("total_count",)
    assert decision.result.rows == ({"total_count": 8},)
    assert decision.result.row_count == 1


def test_real_reader_rejects_result_overflow_without_partial_rows() -> None:
    """真实结果超过上限时应整体失败，不泄露被截断的部分结果。"""
    decision = execute_validated_query(
        _validated_query(OVERFLOW_SQL),
        max_rows=2,
    )

    assert isinstance(decision, AnalyticsQueryExecutionFailed)
    assert (
        decision.reason_code
        == AnalyticsQueryExecutionReasonCode.RESULT_TOO_LARGE
    )


def test_real_timeout_rolls_back_and_next_query_still_succeeds() -> None:
    """真实超时应受控失败，随后查询仍能从干净事务中成功执行。"""
    timed_out = execute_validated_query(
        _validated_query(TIMEOUT_SQL),
        statement_timeout_ms=5,
    )

    assert isinstance(timed_out, AnalyticsQueryExecutionFailed)
    assert (
        timed_out.reason_code
        == AnalyticsQueryExecutionReasonCode.QUERY_TIMEOUT
    )

    recovered = execute_validated_query(_validated_query(SUCCESS_SQL))

    assert isinstance(recovered, AnalyticsQueryExecutionSucceeded)
    assert recovered.result.rows == ({"total_count": 8},)


@pytest.mark.parametrize(
    ("case_id", "raw_sql"),
    [
        pytest.param(case_id, raw_sql, id=case_id)
        for case_id, raw_sql in U6_FROZEN_SQL_CANDIDATES.items()
    ],
)
def test_u6_candidate_passes_u7_u8_and_matches_u3_ground_truth(
    case_id: str,
    raw_sql: str,
) -> None:
    """冻结候选应通过 U7、由 U8 执行并保持 U3 人工标准答案。"""
    decision = execute_validated_query(_validated_query(raw_sql))

    assert isinstance(decision, AnalyticsQueryExecutionSucceeded)
    expected_columns, expected_rows = U3_GROUND_TRUTH_BY_CASE[case_id]
    assert decision.result.columns == expected_columns
    assert decision.result.rows == expected_rows
    assert decision.result.row_count == len(expected_rows)
