from datetime import datetime, timedelta
from decimal import Decimal

import pytest

from app.schemas.analytics_answer import (
    AnalyticsAnswerApplicability,
    AnalyticsAnswerFailed,
    AnalyticsAnswerFailureReasonCode,
    AnalyticsAnswerSucceeded,
    AnalyticsSafeDataSource,
)
from app.schemas.analytics_query import (
    GroupByDimension,
    Metric,
    QueryIntent,
    TargetStage,
)
from app.schemas.analytics_query_execution import (
    AnalyticsQueryExecutionFailed,
    AnalyticsQueryExecutionReasonCode,
    AnalyticsQueryExecutionSucceeded,
    AnalyticsQueryResult,
    AnalyticsResultValue,
)
from app.services.analytics_answer_service import (
    _build_data_sources,
    _build_metric_definition,
    _build_metric_name,
    _build_notices,
    _build_summary,
    _determine_applicability,
    _expected_result_columns,
    _has_consistent_count_values,
    _has_consistent_duration_values,
    _has_consistent_rate_value,
    _has_consistent_rate_values,
    _has_consistent_result_values,
    _has_expected_result_columns,
    _has_expected_result_row_count,
    _has_expected_result_shape,
    _has_expected_metric_value_types,
    _has_expected_ranking_order,
    _has_expected_ungrouped_stage_domain,
    _format_duration,
    _format_percentage,
    build_analytics_answer,
)

COHORT_START_AT = "2026-07-01T00:00:00+08:00"
COHORT_END_AT = "2026-08-01T00:00:00+08:00"
PUBLISHED_AT = datetime.fromisoformat("2026-06-20T09:00:00+08:00")
REQUEST_AT = datetime.fromisoformat("2026-08-20T10:00:00+08:00")
STAGE_DOMAIN = (
    "level_one",
    "wechat_guided",
    "wechat_added",
    "deep_consultation",
)


def query_intent(
    *,
    metric: Metric = Metric.NEW_LEAD_COUNT,
    group_by: GroupByDimension | None = None,
    ranking: dict[str, object] | None = None,
    target_stage: TargetStage | None = None,
    observation_end_at: str | None = None,
    filters: dict[str, object] | None = None,
) -> QueryIntent:
    """构造可指定指标、分组和排名的基础查询意图。"""
    return QueryIntent(
        metric=metric,
        cohort_start_at=COHORT_START_AT,
        cohort_end_at=COHORT_END_AT,
        group_by=group_by,
        ranking=ranking,
        target_stage=target_stage,
        observation_end_at=observation_end_at,
        filters=filters,
    )


def query_result(
    columns: tuple[str, ...],
    rows: tuple[dict[str, object], ...],
) -> AnalyticsQueryResult:
    """根据列和行构造已经 U8 基础 Schema 校验的结果。"""
    return AnalyticsQueryResult.model_validate(
        {
            "columns": columns,
            "rows": rows,
            "row_count": len(rows),
        }
    )


@pytest.mark.parametrize(
    "intent, expected_columns",
    (
        pytest.param(
            query_intent(),
            ("new_lead_count",),
            id="ungrouped_new_lead_count",
        ),
        pytest.param(
            query_intent(
                metric=Metric.WECHAT_ADDED_CONVERSION_RATE,
                group_by=GroupByDimension.SOURCE_PLATFORM,
            ),
            (
                "source_platform",
                "total_count",
                "converted_count",
                "conversion_rate",
            ),
            id="conversion_by_platform",
        ),
        pytest.param(
            query_intent(group_by=GroupByDimension.SOURCE_CONTENT),
            (
                "source_content_id",
                "content_name",
                "platform",
                "published_at",
                "new_lead_count",
            ),
            id="new_lead_count_by_content",
        ),
    ),
)
def test_expected_result_columns_combine_dimension_and_metric_columns(
    intent: QueryIntent,
    expected_columns: tuple[str, ...],
) -> None:
    """预期列由维度列前缀和指标列按顺序组合。"""
    assert _expected_result_columns(intent) == expected_columns


def test_result_columns_require_exact_names_and_order() -> None:
    """实际结果列名和顺序必须与当前意图完全一致。"""
    intent = query_intent()
    result = query_result(
        ("total_count",),
        ({"total_count": 6},),
    )

    assert not _has_expected_result_columns(intent, result)


@pytest.mark.parametrize(
    "intent, row_count, expected",
    (
        pytest.param(
            query_intent(metric=Metric.CURRENT_STAGE_DISTRIBUTION),
            4,
            True,
            id="ungrouped_stage_four_rows",
        ),
        pytest.param(query_intent(), 2, False, id="ungrouped_metric_two_rows"),
        pytest.param(
            query_intent(
                metric=Metric.CURRENT_STAGE_DISTRIBUTION,
                group_by=GroupByDimension.SOURCE_PLATFORM,
            ),
            8,
            True,
            id="grouped_stage_multiple_of_four",
        ),
        pytest.param(
            query_intent(
                metric=Metric.CURRENT_STAGE_DISTRIBUTION,
                group_by=GroupByDimension.SOURCE_PLATFORM,
            ),
            5,
            False,
            id="grouped_stage_incomplete_rows",
        ),
        pytest.param(
            query_intent(
                group_by=GroupByDimension.SOURCE_PLATFORM,
                ranking={"direction": "desc", "limit": 3},
            ),
            4,
            False,
            id="top_n_over_limit",
        ),
    ),
)
def test_result_row_count_follows_intent_shape(
    intent: QueryIntent,
    row_count: int,
    expected: bool,
) -> None:
    """未分组、阶段分组和 TopN 分别使用对应行数规则。"""
    rows = tuple({"value": index} for index in range(row_count))
    result = query_result(("value",), rows)

    assert _has_expected_result_row_count(intent, result) is expected


@pytest.mark.parametrize(
    "stages, expected",
    (
        pytest.param(STAGE_DOMAIN, True, id="complete_ordered_domain"),
        pytest.param(
            ("wechat_added", "level_one", "wechat_guided", "deep_consultation"),
            False,
            id="wrong_order",
        ),
        pytest.param(
            ("level_one", "level_one", "wechat_added", "deep_consultation"),
            False,
            id="duplicate_stage",
        ),
        pytest.param(
            ("level_one", "wechat_guided", "wechat_added", "unknown"),
            False,
            id="unknown_stage",
        ),
    ),
)
def test_ungrouped_stage_domain_requires_all_stages_in_fixed_order(
    stages: tuple[str, ...],
    expected: bool,
) -> None:
    """未分组阶段分布必须完整且按业务顺序返回四阶段。"""
    result = query_result(
        ("stage", "lead_count"),
        tuple({"stage": stage, "lead_count": 0} for stage in stages),
    )

    assert _has_expected_ungrouped_stage_domain(result) is expected


def test_ordinary_grouping_accepts_distinct_platform_and_unknown_group() -> None:
    """普通分组保留来源未知组，不同稳定键各返回一行。"""
    intent = query_intent(group_by=GroupByDimension.SOURCE_PLATFORM)
    result = query_result(
        ("source_platform", "new_lead_count"),
        (
            {"source_platform": "xiaohongshu", "new_lead_count": 3},
            {"source_platform": None, "new_lead_count": 1},
        ),
    )

    assert _has_expected_result_shape(intent, result)


def test_ordinary_grouping_rejects_duplicate_stable_key() -> None:
    """非阶段指标不得将同一维度稳定键返回多行。"""
    intent = query_intent(group_by=GroupByDimension.SOURCE_PLATFORM)
    result = query_result(
        ("source_platform", "new_lead_count"),
        (
            {"source_platform": "xiaohongshu", "new_lead_count": 2},
            {"source_platform": "xiaohongshu", "new_lead_count": 1},
        ),
    )

    assert not _has_expected_result_shape(intent, result)


@pytest.mark.parametrize(
    "source_platform, ranking, expected",
    (
        pytest.param("unknown", None, False, id="unsupported_platform"),
        pytest.param(
            None,
            {"direction": "desc", "limit": 3},
            False,
            id="top_n_unknown_platform",
        ),
    ),
)
def test_platform_group_rejects_invalid_or_ranked_null_dimension(
    source_platform: str | None,
    ranking: dict[str, object] | None,
    expected: bool,
) -> None:
    """平台分组拒绝非受控平台，TopN 另外拒绝未知维度。"""
    intent = query_intent(
        group_by=GroupByDimension.SOURCE_PLATFORM,
        ranking=ranking,
    )
    result = query_result(
        ("source_platform", "new_lead_count"),
        ({"source_platform": source_platform, "new_lead_count": 1},),
    )

    assert _has_expected_result_shape(intent, result) is expected


@pytest.mark.parametrize(
    "content_dimension, expected",
    (
        pytest.param(
            {
                "source_content_id": None,
                "content_name": None,
                "platform": None,
                "published_at": None,
            },
            True,
            id="unknown_content",
        ),
        pytest.param(
            {
                "source_content_id": None,
                "content_name": "不应存在的名称",
                "platform": None,
                "published_at": None,
            },
            False,
            id="unknown_content_with_name",
        ),
        pytest.param(
            {
                "source_content_id": "content_001",
                "content_name": "日常健康管理经验分享",
                "platform": "xiaohongshu",
                "published_at": PUBLISHED_AT,
            },
            True,
            id="identified_content",
        ),
        pytest.param(
            {
                "source_content_id": "content_001",
                "content_name": "日常健康管理经验分享",
                "platform": "xiaohongshu",
                "published_at": "2026-06-20T09:00:00+08:00",
            },
            False,
            id="published_at_wrong_type",
        ),
    ),
)
def test_content_group_requires_self_consistent_identification_fields(
    content_dimension: dict[str, object],
    expected: bool,
) -> None:
    """内容未知时识别字段全空，已知时则必须可识别且时间带时区。"""
    intent = query_intent(group_by=GroupByDimension.SOURCE_CONTENT)
    result = query_result(
        (
            "source_content_id",
            "content_name",
            "platform",
            "published_at",
            "new_lead_count",
        ),
        ({**content_dimension, "new_lead_count": 1},),
    )

    assert _has_expected_result_shape(intent, result) is expected


def test_grouped_stage_distribution_accepts_complete_domain_per_group() -> None:
    """阶段分布允许多个维度组，但每组都必须完整返回四阶段。"""
    intent = query_intent(
        metric=Metric.CURRENT_STAGE_DISTRIBUTION,
        group_by=GroupByDimension.SOURCE_PLATFORM,
    )
    rows = tuple(
        {
            "source_platform": source_platform,
            "stage": stage,
            "lead_count": 0,
        }
        for source_platform in ("xiaohongshu", "douyin")
        for stage in STAGE_DOMAIN
    )
    result = query_result(
        ("source_platform", "stage", "lead_count"),
        rows,
    )

    assert _has_expected_result_shape(intent, result)


def test_grouped_stage_distribution_rejects_unbalanced_stage_groups() -> None:
    """总行数虽是四的倍数，任一分组缺失或重复阶段仍必须拒绝。"""
    intent = query_intent(
        metric=Metric.CURRENT_STAGE_DISTRIBUTION,
        group_by=GroupByDimension.SOURCE_PLATFORM,
    )
    stages_by_platform = {
        "xiaohongshu": STAGE_DOMAIN[:3],
        "douyin": (*STAGE_DOMAIN, "deep_consultation"),
    }
    rows = tuple(
        {
            "source_platform": source_platform,
            "stage": stage,
            "lead_count": 0,
        }
        for source_platform, stages in stages_by_platform.items()
        for stage in stages
    )
    result = query_result(
        ("source_platform", "stage", "lead_count"),
        rows,
    )

    assert result.row_count == 8
    assert not _has_expected_result_shape(intent, result)


def test_grouped_stage_distribution_rejects_conflicting_content_metadata() -> None:
    """同一内容 ID 在四阶段行中必须保持相同识别信息。"""
    intent = query_intent(
        metric=Metric.CURRENT_STAGE_DISTRIBUTION,
        group_by=GroupByDimension.SOURCE_CONTENT,
    )
    rows = tuple(
        {
            "source_content_id": "content_001",
            "content_name": (
                "冲突名称"
                if stage == "deep_consultation"
                else "日常健康管理经验分享"
            ),
            "platform": "xiaohongshu",
            "published_at": PUBLISHED_AT,
            "stage": stage,
            "lead_count": 0,
        }
        for stage in STAGE_DOMAIN
    )
    result = query_result(
        (
            "source_content_id",
            "content_name",
            "platform",
            "published_at",
            "stage",
            "lead_count",
        ),
        rows,
    )

    assert not _has_expected_result_shape(intent, result)


@pytest.mark.parametrize(
    "intent, result, expected",
    (
        pytest.param(
            query_intent(),
            query_result(
                ("new_lead_count",),
                ({"new_lead_count": 6},),
            ),
            True,
            id="integer_count",
        ),
        pytest.param(
            query_intent(),
            query_result(
                ("new_lead_count",),
                ({"new_lead_count": -1},),
            ),
            True,
            id="negative_integer_deferred_to_value_validation",
        ),
        pytest.param(
            query_intent(),
            query_result(
                ("new_lead_count",),
                ({"new_lead_count": True},),
            ),
            False,
            id="boolean_is_not_count",
        ),
        pytest.param(
            query_intent(metric=Metric.PROFESSIONAL_FOLLOW_UP_SUMMARY),
            query_result(
                ("total_count", "review_count", "review_rate"),
                (
                    {
                        "total_count": 6,
                        "review_count": 2,
                        "review_rate": Decimal("0.33333333333333333333"),
                    },
                ),
            ),
            True,
            id="decimal_rate",
        ),
        pytest.param(
            query_intent(metric=Metric.PROFESSIONAL_FOLLOW_UP_SUMMARY),
            query_result(
                ("total_count", "review_count", "review_rate"),
                (
                    {
                        "total_count": 0,
                        "review_count": 0,
                        "review_rate": None,
                    },
                ),
            ),
            True,
            id="null_rate_deferred_to_value_validation",
        ),
        pytest.param(
            query_intent(metric=Metric.PROFESSIONAL_FOLLOW_UP_SUMMARY),
            query_result(
                ("total_count", "review_count", "review_rate"),
                (
                    {
                        "total_count": 6,
                        "review_count": 2,
                        "review_rate": 2 / 6,
                    },
                ),
            ),
            False,
            id="float_rate",
        ),
        pytest.param(
            query_intent(
                metric=Metric.FIRST_STAGE_REACH_DURATION,
                target_stage=TargetStage.WECHAT_ADDED,
            ),
            query_result(
                ("total_count", "valid_sample_count", "median_duration"),
                (
                    {
                        "total_count": 6,
                        "valid_sample_count": 3,
                        "median_duration": timedelta(days=2),
                    },
                ),
            ),
            True,
            id="timedelta_duration",
        ),
        pytest.param(
            query_intent(
                metric=Metric.FIRST_STAGE_REACH_DURATION,
                target_stage=TargetStage.WECHAT_ADDED,
            ),
            query_result(
                ("total_count", "valid_sample_count", "median_duration"),
                (
                    {
                        "total_count": 0,
                        "valid_sample_count": 0,
                        "median_duration": None,
                    },
                ),
            ),
            True,
            id="null_duration_deferred_to_value_validation",
        ),
        pytest.param(
            query_intent(
                metric=Metric.FIRST_STAGE_REACH_DURATION,
                target_stage=TargetStage.WECHAT_ADDED,
            ),
            query_result(
                ("total_count", "valid_sample_count", "median_duration"),
                (
                    {
                        "total_count": 6,
                        "valid_sample_count": 3,
                        "median_duration": "2 days",
                    },
                ),
            ),
            False,
            id="string_duration",
        ),
        pytest.param(
            query_intent(group_by=GroupByDimension.SOURCE_PLATFORM),
            query_result(
                ("source_platform", "new_lead_count"),
                (),
            ),
            True,
            id="empty_grouped_result",
        ),
    ),
)
def test_metric_value_types_follow_column_contract(
    intent: QueryIntent,
    result: AnalyticsQueryResult,
    expected: bool,
) -> None:
    """指标值类型校验不提前代替数值语义校验。"""
    assert _has_expected_metric_value_types(intent, result) is expected


@pytest.mark.parametrize(
    "intent, result, expected",
    (
        pytest.param(
            query_intent(),
            query_result(
                ("new_lead_count",),
                ({"new_lead_count": 6},),
            ),
            True,
            id="non_negative_new_lead_count",
        ),
        pytest.param(
            query_intent(metric=Metric.CURRENT_STAGE_DISTRIBUTION),
            query_result(
                ("stage", "lead_count"),
                ({"stage": "level_one", "lead_count": -1},),
            ),
            False,
            id="negative_stage_count",
        ),
        pytest.param(
            query_intent(metric=Metric.PROFESSIONAL_FOLLOW_UP_SUMMARY),
            query_result(
                ("total_count", "review_count", "review_rate"),
                ({"total_count": 6, "review_count": 7, "review_rate": Decimal("1")},),
            ),
            False,
            id="review_count_exceeds_total",
        ),
        pytest.param(
            query_intent(metric=Metric.WECHAT_ADDED_CONVERSION_RATE),
            query_result(
                ("total_count", "converted_count", "conversion_rate"),
                ({"total_count": 6, "converted_count": 3, "conversion_rate": Decimal("0.5")},),
            ),
            True,
            id="wechat_conversion_subset_count",
        ),
        pytest.param(
            query_intent(metric=Metric.DEEP_CONSULTATION_CONVERSION_RATE),
            query_result(
                ("total_count", "converted_count", "conversion_rate"),
                ({"total_count": 6, "converted_count": 7, "conversion_rate": Decimal("1")},),
            ),
            False,
            id="deep_consultation_count_exceeds_total",
        ),
        pytest.param(
            query_intent(
                metric=Metric.FIRST_STAGE_REACH_DURATION,
                target_stage=TargetStage.WECHAT_ADDED,
            ),
            query_result(
                ("total_count", "valid_sample_count", "median_duration"),
                ({"total_count": 6, "valid_sample_count": 7, "median_duration": timedelta(days=2)},),
            ),
            False,
            id="duration_sample_count_exceeds_total",
        ),
        pytest.param(
            query_intent(
                metric=Metric.PROFESSIONAL_FOLLOW_UP_SUMMARY,
                group_by=GroupByDimension.SOURCE_PLATFORM,
            ),
            query_result(
                ("source_platform", "total_count", "review_count", "review_rate"),
                (),
            ),
            True,
            id="empty_grouped_result",
        ),
    ),
)
def test_count_values_are_non_negative_and_subset_counts_do_not_exceed_total(
    intent: QueryIntent,
    result: AnalyticsQueryResult,
    expected: bool,
) -> None:
    """所有计数非负，复核、转化和有效样本计数不超过总数。"""
    assert _has_consistent_count_values(intent, result) is expected


@pytest.mark.parametrize(
    "row, numerator_column, rate_column, expected",
    (
        pytest.param(
            {
                "total_count": 6,
                "review_count": 2,
                "review_rate": Decimal("0.33333333333333333333"),
            },
            "review_count",
            "review_rate",
            True,
            id="recurring_decimal_within_tolerance",
        ),
        pytest.param(
            {
                "total_count": 6,
                "review_count": 2,
                "review_rate": Decimal("0.333333333333333"),
            },
            "review_count",
            "review_rate",
            False,
            id="decimal_outside_tolerance",
        ),
        pytest.param(
            {"total_count": 0, "review_count": 0, "review_rate": None},
            "review_count",
            "review_rate",
            True,
            id="zero_denominator_null_rate",
        ),
        pytest.param(
            {
                "total_count": 0,
                "review_count": 0,
                "review_rate": Decimal("0"),
            },
            "review_count",
            "review_rate",
            False,
            id="zero_denominator_zero_rate",
        ),
        pytest.param(
            {"total_count": 10, "converted_count": 3, "conversion_rate": None},
            "converted_count",
            "conversion_rate",
            False,
            id="positive_denominator_null_rate",
        ),
        pytest.param(
            {
                "total_count": 10,
                "converted_count": 3,
                "conversion_rate": Decimal("NaN"),
            },
            "converted_count",
            "conversion_rate",
            False,
            id="not_a_number_rate",
        ),
        pytest.param(
            {
                "total_count": 10,
                "converted_count": 3,
                "conversion_rate": Decimal("Infinity"),
            },
            "converted_count",
            "conversion_rate",
            False,
            id="infinite_rate",
        ),
        pytest.param(
            {
                "total_count": 10,
                "converted_count": 0,
                "conversion_rate": Decimal("-0.1"),
            },
            "converted_count",
            "conversion_rate",
            False,
            id="negative_rate",
        ),
        pytest.param(
            {
                "total_count": 10,
                "converted_count": 10,
                "conversion_rate": Decimal("1.1"),
            },
            "converted_count",
            "conversion_rate",
            False,
            id="rate_above_one",
        ),
        pytest.param(
            {
                "total_count": 10,
                "converted_count": 0,
                "conversion_rate": Decimal("0"),
            },
            "converted_count",
            "conversion_rate",
            True,
            id="zero_numerator_zero_rate",
        ),
    ),
)
def test_rate_value_matches_denominator_and_numerator(
    row: dict[str, AnalyticsResultValue],
    numerator_column: str,
    rate_column: str,
    expected: bool,
) -> None:
    """比例必须遵循空分母、有限范围和受控精度一致性规则。"""
    assert (
        _has_consistent_rate_value(
            row,
            numerator_column,
            rate_column,
        )
        is expected
    )


@pytest.mark.parametrize(
    "intent, result, expected",
    (
        pytest.param(
            query_intent(metric=Metric.PROFESSIONAL_FOLLOW_UP_SUMMARY),
            query_result(
                ("total_count", "review_count", "review_rate"),
                (
                    {
                        "total_count": 6,
                        "review_count": 2,
                        "review_rate": Decimal("0.33333333333333333333"),
                    },
                ),
            ),
            True,
            id="professional_review_mapping",
        ),
        pytest.param(
            query_intent(metric=Metric.DEEP_CONSULTATION_CONVERSION_RATE),
            query_result(
                ("total_count", "converted_count", "conversion_rate"),
                (
                    {
                        "total_count": 6,
                        "converted_count": 2,
                        "conversion_rate": Decimal("0.5"),
                    },
                ),
            ),
            False,
            id="conversion_mapping_detects_mismatch",
        ),
        pytest.param(
            query_intent(),
            query_result(
                ("new_lead_count",),
                ({"new_lead_count": 6},),
            ),
            True,
            id="metric_without_rate",
        ),
        pytest.param(
            query_intent(
                metric=Metric.WECHAT_ADDED_CONVERSION_RATE,
                group_by=GroupByDimension.SOURCE_PLATFORM,
            ),
            query_result(
                (
                    "source_platform",
                    "total_count",
                    "converted_count",
                    "conversion_rate",
                ),
                (),
            ),
            True,
            id="empty_grouped_rate_result",
        ),
    ),
)
def test_rate_values_use_metric_column_mapping_for_all_rows(
    intent: QueryIntent,
    result: AnalyticsQueryResult,
    expected: bool,
) -> None:
    """指标映射选择正确分子和比例列，非比例指标与空结果保持合法。"""
    assert _has_consistent_rate_values(intent, result) is expected


@pytest.mark.parametrize(
    "intent, result, expected",
    (
        pytest.param(
            query_intent(),
            query_result(
                ("new_lead_count",),
                ({"new_lead_count": 6},),
            ),
            True,
            id="metric_without_duration",
        ),
        pytest.param(
            query_intent(
                metric=Metric.FIRST_STAGE_REACH_DURATION,
                target_stage=TargetStage.WECHAT_ADDED,
            ),
            query_result(
                ("total_count", "valid_sample_count", "median_duration"),
                (
                    {
                        "total_count": 0,
                        "valid_sample_count": 0,
                        "median_duration": None,
                    },
                ),
            ),
            True,
            id="empty_cohort_without_duration",
        ),
        pytest.param(
            query_intent(
                metric=Metric.FIRST_STAGE_REACH_DURATION,
                target_stage=TargetStage.WECHAT_ADDED,
            ),
            query_result(
                ("total_count", "valid_sample_count", "median_duration"),
                (
                    {
                        "total_count": 10,
                        "valid_sample_count": 0,
                        "median_duration": timedelta(0),
                    },
                ),
            ),
            False,
            id="zero_valid_samples_with_duration",
        ),
        pytest.param(
            query_intent(
                metric=Metric.FIRST_STAGE_REACH_DURATION,
                target_stage=TargetStage.WECHAT_ADDED,
            ),
            query_result(
                ("total_count", "valid_sample_count", "median_duration"),
                (
                    {
                        "total_count": 10,
                        "valid_sample_count": 3,
                        "median_duration": timedelta(days=2),
                    },
                ),
            ),
            True,
            id="positive_valid_samples_with_duration",
        ),
        pytest.param(
            query_intent(
                metric=Metric.FIRST_STAGE_REACH_DURATION,
                target_stage=TargetStage.WECHAT_ADDED,
            ),
            query_result(
                ("total_count", "valid_sample_count", "median_duration"),
                (
                    {
                        "total_count": 10,
                        "valid_sample_count": 3,
                        "median_duration": timedelta(0),
                    },
                ),
            ),
            True,
            id="zero_duration_is_non_negative",
        ),
        pytest.param(
            query_intent(
                metric=Metric.FIRST_STAGE_REACH_DURATION,
                target_stage=TargetStage.WECHAT_ADDED,
            ),
            query_result(
                ("total_count", "valid_sample_count", "median_duration"),
                (
                    {
                        "total_count": 10,
                        "valid_sample_count": 3,
                        "median_duration": None,
                    },
                ),
            ),
            False,
            id="positive_valid_samples_without_duration",
        ),
        pytest.param(
            query_intent(
                metric=Metric.FIRST_STAGE_REACH_DURATION,
                target_stage=TargetStage.WECHAT_ADDED,
            ),
            query_result(
                ("total_count", "valid_sample_count", "median_duration"),
                (
                    {
                        "total_count": 10,
                        "valid_sample_count": 3,
                        "median_duration": timedelta(seconds=-1),
                    },
                ),
            ),
            False,
            id="negative_duration",
        ),
        pytest.param(
            query_intent(
                metric=Metric.FIRST_STAGE_REACH_DURATION,
                group_by=GroupByDimension.SOURCE_PLATFORM,
                target_stage=TargetStage.WECHAT_ADDED,
            ),
            query_result(
                (
                    "source_platform",
                    "total_count",
                    "valid_sample_count",
                    "median_duration",
                ),
                (),
            ),
            True,
            id="empty_grouped_duration_result",
        ),
    ),
)
def test_duration_values_follow_valid_sample_contract(
    intent: QueryIntent,
    result: AnalyticsQueryResult,
    expected: bool,
) -> None:
    """中位用时仅在存在有效样本时出现，并且必须是非负值。"""
    assert _has_consistent_duration_values(intent, result) is expected


@pytest.mark.parametrize(
    "intent, result, expected",
    (
        pytest.param(
            query_intent(metric=Metric.WECHAT_ADDED_CONVERSION_RATE),
            query_result(
                ("total_count", "converted_count", "conversion_rate"),
                (
                    {
                        "total_count": 6,
                        "converted_count": 3,
                        "conversion_rate": Decimal("0.5"),
                    },
                ),
            ),
            True,
            id="all_value_checks_pass",
        ),
        pytest.param(
            query_intent(),
            query_result(
                ("new_lead_count",),
                ({"new_lead_count": -1},),
            ),
            False,
            id="count_check_fails",
        ),
        pytest.param(
            query_intent(metric=Metric.PROFESSIONAL_FOLLOW_UP_SUMMARY),
            query_result(
                ("total_count", "review_count", "review_rate"),
                (
                    {
                        "total_count": 6,
                        "review_count": 2,
                        "review_rate": Decimal("0.5"),
                    },
                ),
            ),
            False,
            id="rate_check_fails",
        ),
        pytest.param(
            query_intent(
                metric=Metric.FIRST_STAGE_REACH_DURATION,
                target_stage=TargetStage.WECHAT_ADDED,
            ),
            query_result(
                ("total_count", "valid_sample_count", "median_duration"),
                (
                    {
                        "total_count": 6,
                        "valid_sample_count": 3,
                        "median_duration": timedelta(seconds=-1),
                    },
                ),
            ),
            False,
            id="duration_check_fails",
        ),
    ),
)
def test_result_value_consistency_requires_all_subchecks_to_pass(
    intent: QueryIntent,
    result: AnalyticsQueryResult,
    expected: bool,
) -> None:
    """计数、比例和用时任一不一致都使完整数值校验失败。"""
    assert _has_consistent_result_values(intent, result) is expected


@pytest.mark.parametrize(
    "intent, result, expected",
    (
        pytest.param(
            query_intent(
                group_by=GroupByDimension.SOURCE_CONTENT,
                ranking={"direction": "desc", "limit": 3},
            ),
            query_result(
                (
                    "source_content_id",
                    "content_name",
                    "platform",
                    "published_at",
                    "new_lead_count",
                ),
                (),
            ),
            AnalyticsAnswerApplicability.APPLICABLE,
            id="empty_new_lead_top_n_is_applicable",
        ),
        pytest.param(
            query_intent(
                metric=Metric.CURRENT_STAGE_DISTRIBUTION,
                group_by=GroupByDimension.SOURCE_PLATFORM,
            ),
            query_result(
                ("source_platform", "stage", "lead_count"),
                (),
            ),
            AnalyticsAnswerApplicability.APPLICABLE,
            id="empty_grouped_stage_is_applicable",
        ),
        pytest.param(
            query_intent(
                metric=Metric.PROFESSIONAL_FOLLOW_UP_SUMMARY,
                group_by=GroupByDimension.SOURCE_PLATFORM,
            ),
            query_result(
                ("source_platform", "total_count", "review_count", "review_rate"),
                (),
            ),
            AnalyticsAnswerApplicability.NOT_APPLICABLE,
            id="empty_grouped_professional_summary",
        ),
        pytest.param(
            query_intent(metric=Metric.PROFESSIONAL_FOLLOW_UP_SUMMARY),
            query_result(
                ("total_count", "review_count", "review_rate"),
                ({"total_count": 0, "review_count": 0, "review_rate": None},),
            ),
            AnalyticsAnswerApplicability.PARTIALLY_APPLICABLE,
            id="professional_zero_denominator_retains_count_facts",
        ),
        pytest.param(
            query_intent(metric=Metric.PROFESSIONAL_FOLLOW_UP_SUMMARY),
            query_result(
                ("total_count", "review_count", "review_rate"),
                (
                    {
                        "total_count": 6,
                        "review_count": 2,
                        "review_rate": Decimal("0.33333333333333333333"),
                    },
                ),
            ),
            AnalyticsAnswerApplicability.APPLICABLE,
            id="professional_summary_with_denominator",
        ),
        pytest.param(
            query_intent(metric=Metric.WECHAT_ADDED_CONVERSION_RATE),
            query_result(
                ("total_count", "converted_count", "conversion_rate"),
                ({"total_count": 0, "converted_count": 0, "conversion_rate": None},),
            ),
            AnalyticsAnswerApplicability.NOT_APPLICABLE,
            id="conversion_without_denominator",
        ),
        pytest.param(
            query_intent(
                metric=Metric.DEEP_CONSULTATION_CONVERSION_RATE,
                group_by=GroupByDimension.SOURCE_PLATFORM,
            ),
            query_result(
                (
                    "source_platform",
                    "total_count",
                    "converted_count",
                    "conversion_rate",
                ),
                (
                    {
                        "source_platform": "xiaohongshu",
                        "total_count": 6,
                        "converted_count": 2,
                        "conversion_rate": Decimal("0.33333333333333333333"),
                    },
                    {
                        "source_platform": "douyin",
                        "total_count": 0,
                        "converted_count": 0,
                        "conversion_rate": None,
                    },
                ),
            ),
            AnalyticsAnswerApplicability.PARTIALLY_APPLICABLE,
            id="mixed_conversion_groups",
        ),
        pytest.param(
            query_intent(
                metric=Metric.FIRST_STAGE_REACH_DURATION,
                target_stage=TargetStage.WECHAT_ADDED,
            ),
            query_result(
                ("total_count", "valid_sample_count", "median_duration"),
                (
                    {
                        "total_count": 6,
                        "valid_sample_count": 0,
                        "median_duration": None,
                    },
                ),
            ),
            AnalyticsAnswerApplicability.NOT_APPLICABLE,
            id="duration_without_valid_samples",
        ),
        pytest.param(
            query_intent(
                metric=Metric.FIRST_STAGE_REACH_DURATION,
                target_stage=TargetStage.WECHAT_ADDED,
            ),
            query_result(
                ("total_count", "valid_sample_count", "median_duration"),
                (
                    {
                        "total_count": 6,
                        "valid_sample_count": 3,
                        "median_duration": timedelta(days=2),
                    },
                ),
            ),
            AnalyticsAnswerApplicability.APPLICABLE,
            id="duration_with_valid_samples",
        ),
        pytest.param(
            query_intent(
                metric=Metric.FIRST_STAGE_REACH_DURATION,
                group_by=GroupByDimension.SOURCE_PLATFORM,
                target_stage=TargetStage.WECHAT_ADDED,
            ),
            query_result(
                (
                    "source_platform",
                    "total_count",
                    "valid_sample_count",
                    "median_duration",
                ),
                (
                    {
                        "source_platform": "xiaohongshu",
                        "total_count": 6,
                        "valid_sample_count": 3,
                        "median_duration": timedelta(days=2),
                    },
                    {
                        "source_platform": "douyin",
                        "total_count": 2,
                        "valid_sample_count": 0,
                        "median_duration": None,
                    },
                ),
            ),
            AnalyticsAnswerApplicability.PARTIALLY_APPLICABLE,
            id="mixed_duration_groups",
        ),
    ),
)
def test_applicability_depends_on_metric_calculation_basis(
    intent: QueryIntent,
    result: AnalyticsQueryResult,
    expected: AnalyticsAnswerApplicability,
) -> None:
    """适用性区分计数事实、派生指标计算基础及混合分组。"""
    assert _determine_applicability(intent, result) == expected


@pytest.mark.parametrize(
    "intent, expected_name, definition_fragment",
    (
        pytest.param(
            query_intent(),
            "新增线索数",
            "按 lead_id 去重",
            id="new_lead_count",
        ),
        pytest.param(
            query_intent(metric=Metric.CURRENT_STAGE_DISTRIBUTION),
            "当前阶段分布",
            "当前承接阶段快照",
            id="current_stage_distribution",
        ),
        pytest.param(
            query_intent(metric=Metric.PROFESSIONAL_FOLLOW_UP_SUMMARY),
            "专业复核数量与比例",
            "仅用于运营分流",
            id="professional_follow_up_summary",
        ),
        pytest.param(
            query_intent(metric=Metric.WECHAT_ADDED_CONVERSION_RATE),
            "加企微转化率",
            "明确加企微阶段事件",
            id="wechat_added_conversion_rate",
        ),
        pytest.param(
            query_intent(metric=Metric.DEEP_CONSULTATION_CONVERSION_RATE),
            "深度咨询转化率",
            "明确深度咨询阶段事件",
            id="deep_consultation_conversion_rate",
        ),
        pytest.param(
            query_intent(
                metric=Metric.FIRST_STAGE_REACH_DURATION,
                target_stage=TargetStage.WECHAT_ADDED,
            ),
            "首次加企微推进用时",
            "首次到达“已添加企微”",
            id="first_wechat_added_duration",
        ),
        pytest.param(
            query_intent(
                metric=Metric.FIRST_STAGE_REACH_DURATION,
                target_stage=TargetStage.DEEP_CONSULTATION,
            ),
            "首次深度咨询推进用时",
            "首次到达“深度咨询”",
            id="first_deep_consultation_duration",
        ),
    ),
)
def test_metric_text_uses_shared_definition_and_target_stage(
    intent: QueryIntent,
    expected_name: str,
    definition_fragment: str,
) -> None:
    """指标名称和定义复用共享语义，并展开推进用时的目标阶段。"""
    assert _build_metric_name(intent) == expected_name
    assert definition_fragment in _build_metric_definition(intent)


@pytest.mark.parametrize(
    "intent, expected_safe_objects",
    (
        pytest.param(
            query_intent(),
            (AnalyticsSafeDataSource.LEADS,),
            id="new_lead_count_uses_leads",
        ),
        pytest.param(
            query_intent(group_by=GroupByDimension.SOURCE_CONTENT),
            (
                AnalyticsSafeDataSource.LEADS,
                AnalyticsSafeDataSource.PUBLISHED_CONTENTS,
            ),
            id="content_group_adds_published_contents",
        ),
        pytest.param(
            query_intent(metric=Metric.CURRENT_STAGE_DISTRIBUTION),
            (AnalyticsSafeDataSource.LEADS,),
            id="stage_snapshot_uses_leads",
        ),
        pytest.param(
            query_intent(metric=Metric.WECHAT_ADDED_CONVERSION_RATE),
            (
                AnalyticsSafeDataSource.LEADS,
                AnalyticsSafeDataSource.LEAD_STAGE_EVENTS,
            ),
            id="conversion_uses_leads_and_events",
        ),
        pytest.param(
            query_intent(
                metric=Metric.FIRST_STAGE_REACH_DURATION,
                group_by=GroupByDimension.SOURCE_CONTENT,
                target_stage=TargetStage.WECHAT_ADDED,
            ),
            (
                AnalyticsSafeDataSource.LEADS,
                AnalyticsSafeDataSource.LEAD_STAGE_EVENTS,
                AnalyticsSafeDataSource.PUBLISHED_CONTENTS,
            ),
            id="duration_content_group_uses_all_three_sources",
        ),
    ),
)
def test_data_sources_follow_metric_and_content_grouping(
    intent: QueryIntent,
    expected_safe_objects: tuple[AnalyticsSafeDataSource, ...],
) -> None:
    """数据来源只包含当前指标和分组真实使用的安全对象。"""
    data_sources = _build_data_sources(intent)

    assert tuple(source.safe_object for source in data_sources) == (
        expected_safe_objects
    )
    assert all(source.display_name.endswith("安全分析视图") for source in data_sources)


@pytest.mark.parametrize(
    "intent, applicability, expected_notices",
    (
        pytest.param(
            query_intent(),
            AnalyticsAnswerApplicability.APPLICABLE,
            (
                "线索按首次建档时间归入批次，同一平台账号重复联系不重复计数。",
            ),
            id="new_lead_count_base_notice",
        ),
        pytest.param(
            query_intent(
                metric=Metric.CURRENT_STAGE_DISTRIBUTION,
                group_by=GroupByDimension.SOURCE_PLATFORM,
            ),
            AnalyticsAnswerApplicability.APPLICABLE,
            (
                "当前阶段是本次查询时点的快照，不代表历史时点状态。",
                "普通分组保留来源未知的有效线索。",
            ),
            id="ordinary_grouping_notice",
        ),
        pytest.param(
            query_intent(
                metric=Metric.WECHAT_ADDED_CONVERSION_RATE,
                group_by=GroupByDimension.SOURCE_PLATFORM,
                ranking={"direction": "desc", "limit": 3},
            ),
            AnalyticsAnswerApplicability.APPLICABLE,
            (
                "转化按线索建档批次归属，并累计观察至截止时点；只认明确阶段事件，不由当前阶段反推。",
                "TopN 排除来源未知的分组，只表示当前筛选条件下的排序结果。",
                "转化率 TopN 还会排除没有有效分母的分组。",
            ),
            id="conversion_top_n_notices",
        ),
        pytest.param(
            query_intent(
                metric=Metric.FIRST_STAGE_REACH_DURATION,
                group_by=GroupByDimension.SOURCE_CONTENT,
                ranking={"direction": "asc", "limit": 3},
                target_stage=TargetStage.WECHAT_ADDED,
            ),
            AnalyticsAnswerApplicability.APPLICABLE,
            (
                "中位数只使用已到达目标阶段的有效样本；未到达线索不按零用时计入。",
                "TopN 排除来源未知的分组，只表示当前筛选条件下的排序结果。",
                "推进用时 TopN 还会排除没有有效样本的分组。",
            ),
            id="duration_top_n_notices",
        ),
        pytest.param(
            query_intent(metric=Metric.PROFESSIONAL_FOLLOW_UP_SUMMARY),
            AnalyticsAnswerApplicability.PARTIALLY_APPLICABLE,
            (
                "专业复核是运营分流标记，不代表已完成专业判断或医疗结论。",
                "部分结果只包含有效数量事实，比例或部分分组不适用。",
            ),
            id="professional_partial_notice",
        ),
        pytest.param(
            query_intent(metric=Metric.DEEP_CONSULTATION_CONVERSION_RATE),
            AnalyticsAnswerApplicability.NOT_APPLICABLE,
            (
                "转化按线索建档批次归属，并累计观察至截止时点；只认明确阶段事件，不由当前阶段反推。",
                "当前结果没有有效分母，转化率不适用。",
            ),
            id="conversion_not_applicable_notice",
        ),
        pytest.param(
            query_intent(
                metric=Metric.FIRST_STAGE_REACH_DURATION,
                group_by=GroupByDimension.SOURCE_PLATFORM,
                target_stage=TargetStage.DEEP_CONSULTATION,
            ),
            AnalyticsAnswerApplicability.PARTIALLY_APPLICABLE,
            (
                "中位数只使用已到达目标阶段的有效样本；未到达线索不按零用时计入。",
                "普通分组保留来源未知的有效线索。",
                "部分分组没有有效样本，对应中位推进用时不适用。",
            ),
            id="duration_partial_group_notice",
        ),
    ),
)
def test_notices_combine_metric_query_shape_and_applicability_boundaries(
    intent: QueryIntent,
    applicability: AnalyticsAnswerApplicability,
    expected_notices: tuple[str, ...],
) -> None:
    """提示按稳定顺序组合指标口径、分组排名及适用性边界。"""
    assert _build_notices(intent, applicability) == expected_notices


@pytest.mark.parametrize(
    "intent, result, expected",
    (
        pytest.param(
            query_intent(
                group_by=GroupByDimension.SOURCE_CONTENT,
                ranking={"direction": "desc", "limit": 3},
            ),
            query_result(
                ("source_content_id", "new_lead_count"),
                (
                    {"source_content_id": "content_001", "new_lead_count": 3},
                    {"source_content_id": "content_002", "new_lead_count": 2},
                ),
            ),
            True,
            id="descending_count",
        ),
        pytest.param(
            query_intent(
                group_by=GroupByDimension.SOURCE_CONTENT,
                ranking={"direction": "desc", "limit": 3},
            ),
            query_result(
                ("source_content_id", "new_lead_count"),
                (
                    {"source_content_id": "content_001", "new_lead_count": 2},
                    {"source_content_id": "content_002", "new_lead_count": 3},
                ),
            ),
            False,
            id="wrong_descending_count",
        ),
        pytest.param(
            query_intent(
                group_by=GroupByDimension.SOURCE_CONTENT,
                ranking={"direction": "desc", "limit": 3},
            ),
            query_result(
                ("source_content_id", "new_lead_count"),
                (
                    {"source_content_id": "content_001", "new_lead_count": 2},
                    {"source_content_id": "content_002", "new_lead_count": 2},
                ),
            ),
            True,
            id="tie_uses_ascending_stable_key",
        ),
        pytest.param(
            query_intent(
                group_by=GroupByDimension.SOURCE_CONTENT,
                ranking={"direction": "desc", "limit": 3},
            ),
            query_result(
                ("source_content_id", "new_lead_count"),
                (
                    {"source_content_id": "content_002", "new_lead_count": 2},
                    {"source_content_id": "content_001", "new_lead_count": 2},
                ),
            ),
            False,
            id="wrong_tie_stable_key_order",
        ),
        pytest.param(
            query_intent(
                metric=Metric.WECHAT_ADDED_CONVERSION_RATE,
                group_by=GroupByDimension.SOURCE_PLATFORM,
                ranking={"direction": "desc", "limit": 3},
            ),
            query_result(
                ("source_platform", "conversion_rate"),
                ({"source_platform": "xiaohongshu", "conversion_rate": None},),
            ),
            False,
            id="null_ranking_value",
        ),
        pytest.param(
            query_intent(
                metric=Metric.FIRST_STAGE_REACH_DURATION,
                group_by=GroupByDimension.SOURCE_PLATFORM,
                ranking={"direction": "asc", "limit": 3},
                target_stage=TargetStage.WECHAT_ADDED,
            ),
            query_result(
                ("source_platform", "median_duration"),
                (
                    {
                        "source_platform": "douyin",
                        "median_duration": timedelta(days=1),
                    },
                    {
                        "source_platform": "xiaohongshu",
                        "median_duration": timedelta(days=2),
                    },
                ),
            ),
            True,
            id="ascending_duration",
        ),
    ),
)
def test_top_n_order_requires_value_direction_and_stable_ties(
    intent: QueryIntent,
    result: AnalyticsQueryResult,
    expected: bool,
) -> None:
    """TopN 排名值必须存在，并遵循方向与并列稳定键顺序。"""
    assert _has_expected_ranking_order(intent, result) is expected


@pytest.mark.parametrize(
    "rate, expected",
    (
        pytest.param(None, "不适用", id="not_applicable"),
        pytest.param(Decimal("0"), "0%", id="zero"),
        pytest.param(Decimal("0.5"), "50%", id="half"),
        pytest.param(
            Decimal("0.33333333333333333333"),
            "33.33%",
            id="recurring_round_down",
        ),
        pytest.param(
            Decimal("0.66666666666666666667"),
            "66.67%",
            id="recurring_round_up",
        ),
    ),
)
def test_percentage_format_has_two_decimal_places_at_most(
    rate: Decimal | None,
    expected: str,
) -> None:
    """百分比四舍五入到两位并移除无意义末尾零。"""
    assert _format_percentage(rate) == expected


@pytest.mark.parametrize(
    "duration, expected",
    (
        pytest.param(None, "不适用", id="not_applicable"),
        pytest.param(timedelta(0), "0秒", id="zero"),
        pytest.param(timedelta(days=2), "2天", id="days"),
        pytest.param(
            timedelta(days=3, hours=12),
            "3天12小时",
            id="days_and_hours",
        ),
        pytest.param(
            timedelta(hours=1, minutes=30),
            "1小时30分钟",
            id="hours_and_minutes",
        ),
        pytest.param(
            timedelta(microseconds=500_000),
            "0.5秒",
            id="fractional_second",
        ),
    ),
)
def test_duration_format_uses_chinese_time_components(
    duration: timedelta | None,
    expected: str,
) -> None:
    """推进用时保留非零时间分量，并明确空值和零用时。"""
    assert _format_duration(duration) == expected


def test_ungrouped_new_lead_summary_contains_exact_cohort_and_count() -> None:
    """新增线索摘要同时展示左闭右开批次范围和计数。"""
    intent = query_intent()
    result = query_result(
        ("new_lead_count",),
        ({"new_lead_count": 6},),
    )

    assert _build_summary(intent, result, REQUEST_AT) == (
        "批次时间范围为 [2026-07-01 00:00:00+08:00, "
        "2026-08-01 00:00:00+08:00)；新增线索6条。"
    )


def test_ungrouped_stage_summary_contains_request_snapshot_time() -> None:
    """当前阶段摘要明确请求时点并展示完整四阶段。"""
    intent = query_intent(metric=Metric.CURRENT_STAGE_DISTRIBUTION)
    result = query_result(
        ("stage", "lead_count"),
        tuple(
            {"stage": stage, "lead_count": count}
            for stage, count in zip(STAGE_DOMAIN, (2, 0, 2, 2))
        ),
    )

    summary = _build_summary(intent, result, REQUEST_AT)

    assert "查询时点为 2026-08-20 10:00:00+08:00" in summary
    assert "一级线索2条、已引导企微0条、已添加企微2条、深度咨询2条" in summary


def test_professional_summary_preserves_zero_over_zero_as_not_applicable() -> None:
    """专业复核摘要保留零计数，但不会把零分母显示成零比例。"""
    intent = query_intent(metric=Metric.PROFESSIONAL_FOLLOW_UP_SUMMARY)
    result = query_result(
        ("total_count", "review_count", "review_rate"),
        ({"total_count": 0, "review_count": 0, "review_rate": None},),
    )

    summary = _build_summary(intent, result, REQUEST_AT)

    assert "批次线索0条、需要专业复核0条、专业复核比例不适用" in summary
    assert "0%" not in summary


def test_conversion_summary_contains_observation_time_and_percentage() -> None:
    """累计转化摘要同时展示批次、观察截止时点、分子分母和比例。"""
    intent = query_intent(
        metric=Metric.WECHAT_ADDED_CONVERSION_RATE,
        observation_end_at="2026-09-01T00:00:00+08:00",
    )
    result = query_result(
        ("total_count", "converted_count", "conversion_rate"),
        (
            {
                "total_count": 6,
                "converted_count": 3,
                "conversion_rate": Decimal("0.5"),
            },
        ),
    )

    summary = _build_summary(intent, result, REQUEST_AT)

    assert "观察截止时点为 2026-09-01 00:00:00+08:00" in summary
    assert "批次线索6条、已添加企微3条、转化率50%" in summary


def test_duration_summary_contains_total_valid_samples_and_median() -> None:
    """推进用时摘要不丢失批次总数、有效样本数或中位数。"""
    intent = query_intent(
        metric=Metric.FIRST_STAGE_REACH_DURATION,
        target_stage=TargetStage.DEEP_CONSULTATION,
        observation_end_at="2026-09-01T00:00:00+08:00",
    )
    result = query_result(
        ("total_count", "valid_sample_count", "median_duration"),
        (
            {
                "total_count": 6,
                "valid_sample_count": 2,
                "median_duration": timedelta(days=3, hours=12),
            },
        ),
    )

    summary = _build_summary(intent, result, REQUEST_AT)

    assert "批次线索6条、有效样本2条、中位推进用时3天12小时" in summary


def test_platform_group_summary_lists_all_groups_in_stable_order() -> None:
    """普通平台分组稳定展示已知平台和来源未知组。"""
    intent = query_intent(group_by=GroupByDimension.SOURCE_PLATFORM)
    result = query_result(
        ("source_platform", "new_lead_count"),
        (
            {"source_platform": "xiaohongshu", "new_lead_count": 3},
            {"source_platform": None, "new_lead_count": 1},
            {"source_platform": "douyin", "new_lead_count": 2},
        ),
    )

    summary = _build_summary(intent, result, REQUEST_AT)

    assert "按来源平台分组共返回3组" in summary
    assert summary.index("抖音：新增线索2条") < summary.index("小红书：新增线索3条")
    assert summary.index("小红书：新增线索3条") < summary.index("来源平台未知：新增线索1条")


def test_empty_content_top_n_summary_preserves_filter_and_ranking_boundary() -> None:
    """空 TopN 仍说明筛选、分组和没有可排名对象，不伪造排名项。"""
    intent = query_intent(
        group_by=GroupByDimension.SOURCE_CONTENT,
        ranking={"direction": "desc", "limit": 3},
        filters={"source_platform": "xiaohongshu"},
    )
    result = query_result(
        (
            "source_content_id",
            "content_name",
            "platform",
            "published_at",
            "new_lead_count",
        ),
        (),
    )

    summary = _build_summary(intent, result, REQUEST_AT)

    assert "来源平台筛选为“小红书”" in summary
    assert "按来源内容排名没有返回可进入排名的分组" in summary


def test_ordinary_content_summary_caps_display_without_mutating_result() -> None:
    """普通内容分组稳定展示前十组，同时保留原始十一组及其顺序。"""
    intent = query_intent(group_by=GroupByDimension.SOURCE_CONTENT)
    rows = tuple(
        {
            "source_content_id": f"content_{index:03d}",
            "content_name": f"内容{index}",
            "platform": "xiaohongshu",
            "published_at": PUBLISHED_AT,
            "new_lead_count": index,
        }
        for index in range(11, 0, -1)
    )
    result = query_result(
        (
            "source_content_id",
            "content_name",
            "platform",
            "published_at",
            "new_lead_count",
        ),
        rows,
    )
    original_rows = result.rows

    summary = _build_summary(intent, result, REQUEST_AT)

    assert "摘要按稳定键展示前10组，完整11组保留在结构化结果中" in summary
    assert "ID：content_001" in summary
    assert "ID：content_010" in summary
    assert "ID：content_011" not in summary
    assert result.rows == original_rows


def test_grouped_stage_summary_organizes_four_stages_per_platform() -> None:
    """阶段分组摘要按平台组织每组完整四阶段，而不是平铺事件行。"""
    intent = query_intent(
        metric=Metric.CURRENT_STAGE_DISTRIBUTION,
        group_by=GroupByDimension.SOURCE_PLATFORM,
    )
    rows = tuple(
        {
            "source_platform": source_platform,
            "stage": stage,
            "lead_count": count,
        }
        for source_platform, counts in (
            ("xiaohongshu", (1, 0, 1, 1)),
            ("douyin", (1, 0, 1, 1)),
        )
        for stage, count in zip(STAGE_DOMAIN, counts)
    )
    result = query_result(
        ("source_platform", "stage", "lead_count"),
        rows,
    )

    summary = _build_summary(intent, result, REQUEST_AT)

    assert "按来源平台分组共返回2组" in summary
    assert "抖音：一级线索1条、已引导企微0条、已添加企微1条、深度咨询1条" in summary
    assert "小红书：一级线索1条、已引导企微0条、已添加企微1条、深度咨询1条" in summary


def test_nonempty_top_n_summary_preserves_verified_ranking_order() -> None:
    """非空 TopN 摘要按已经验证的数据库顺序展示全部返回项。"""
    intent = query_intent(
        group_by=GroupByDimension.SOURCE_CONTENT,
        ranking={"direction": "desc", "limit": 3},
    )
    result = query_result(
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
                "content_name": "内容一",
                "platform": "xiaohongshu",
                "published_at": PUBLISHED_AT,
                "new_lead_count": 3,
            },
            {
                "source_content_id": "content_002",
                "content_name": "内容二",
                "platform": "douyin",
                "published_at": PUBLISHED_AT,
                "new_lead_count": 2,
            },
        ),
    )

    summary = _build_summary(intent, result, REQUEST_AT)

    assert "按来源内容分组并按新增线索数降序返回2项" in summary
    assert summary.index("ID：content_001") < summary.index("ID：content_002")


def test_public_answer_maps_execution_failure_and_preserves_u8_reason() -> None:
    """U8 执行失败直接形成受控失败回答，不尝试解释数据。"""
    intent = query_intent()
    execution = AnalyticsQueryExecutionFailed(
        status="failed",
        reason_code=AnalyticsQueryExecutionReasonCode.QUERY_TIMEOUT,
    )

    answer = build_analytics_answer(intent, execution, REQUEST_AT)

    assert isinstance(answer, AnalyticsAnswerFailed)
    assert answer.reason_code == AnalyticsAnswerFailureReasonCode.EXECUTION_FAILED
    assert answer.execution_reason_code == AnalyticsQueryExecutionReasonCode.QUERY_TIMEOUT
    assert answer.request_at == REQUEST_AT
    assert answer.query_intent is intent


def test_public_answer_rejects_result_shape_before_value_interpretation() -> None:
    """U8 成功但列合同错误时，以结果结构失败结束。"""
    intent = query_intent()
    execution = AnalyticsQueryExecutionSucceeded(
        status="succeeded",
        result=query_result(
            ("total_count",),
            ({"total_count": -1},),
        ),
    )

    answer = build_analytics_answer(intent, execution, REQUEST_AT)

    assert isinstance(answer, AnalyticsAnswerFailed)
    assert answer.reason_code == AnalyticsAnswerFailureReasonCode.RESULT_SHAPE_MISMATCH
    assert answer.execution_reason_code is None


def test_public_answer_rejects_semantically_inconsistent_values() -> None:
    """结构正确但计数为负时，以结果值语义不一致结束。"""
    intent = query_intent()
    execution = AnalyticsQueryExecutionSucceeded(
        status="succeeded",
        result=query_result(
            ("new_lead_count",),
            ({"new_lead_count": -1},),
        ),
    )

    answer = build_analytics_answer(intent, execution, REQUEST_AT)

    assert isinstance(answer, AnalyticsAnswerFailed)
    assert answer.reason_code == AnalyticsAnswerFailureReasonCode.RESULT_VALUE_INCONSISTENT
    assert answer.execution_reason_code is None


def test_public_answer_builds_complete_success_without_replacing_result() -> None:
    """成功回答复用原始结果并补齐适用性、语义、来源、摘要和提示。"""
    intent = query_intent()
    result = query_result(
        ("new_lead_count",),
        ({"new_lead_count": 6},),
    )
    execution = AnalyticsQueryExecutionSucceeded(
        status="succeeded",
        result=result,
    )

    answer = build_analytics_answer(intent, execution, REQUEST_AT)

    assert isinstance(answer, AnalyticsAnswerSucceeded)
    assert answer.applicability == AnalyticsAnswerApplicability.APPLICABLE
    assert answer.metric_name == "新增线索数"
    assert "按 lead_id 去重" in answer.metric_definition
    assert "新增线索6条" in answer.summary
    assert answer.result is result
    assert tuple(source.safe_object for source in answer.data_sources) == (
        AnalyticsSafeDataSource.LEADS,
    )
    assert answer.notices == (
        "线索按首次建档时间归入批次，同一平台账号重复联系不重复计数。",
    )


def test_public_answer_returns_not_applicable_conversion_with_supporting_facts() -> None:
    """零分母转化结果仍返回事实，但明确标记指标不适用。"""
    intent = query_intent(
        metric=Metric.WECHAT_ADDED_CONVERSION_RATE,
        observation_end_at="2026-09-01T00:00:00+08:00",
    )
    result = query_result(
        ("total_count", "converted_count", "conversion_rate"),
        ({"total_count": 0, "converted_count": 0, "conversion_rate": None},),
    )
    execution = AnalyticsQueryExecutionSucceeded(
        status="succeeded",
        result=result,
    )

    answer = build_analytics_answer(intent, execution, REQUEST_AT)

    assert isinstance(answer, AnalyticsAnswerSucceeded)
    assert answer.applicability == AnalyticsAnswerApplicability.NOT_APPLICABLE
    assert "批次线索0条、已添加企微0条、转化率不适用" in answer.summary
    assert "当前结果没有有效分母，转化率不适用。" in answer.notices


def test_public_answer_rejects_wrong_top_n_order_as_shape_mismatch() -> None:
    """排序方向错误的返回结果不得被包装成可信 TopN。"""
    intent = query_intent(
        group_by=GroupByDimension.SOURCE_CONTENT,
        ranking={"direction": "desc", "limit": 3},
    )
    result = query_result(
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
                "content_name": "内容一",
                "platform": "xiaohongshu",
                "published_at": PUBLISHED_AT,
                "new_lead_count": 2,
            },
            {
                "source_content_id": "content_002",
                "content_name": "内容二",
                "platform": "douyin",
                "published_at": PUBLISHED_AT,
                "new_lead_count": 3,
            },
        ),
    )
    execution = AnalyticsQueryExecutionSucceeded(
        status="succeeded",
        result=result,
    )

    answer = build_analytics_answer(intent, execution, REQUEST_AT)

    assert isinstance(answer, AnalyticsAnswerFailed)
    assert answer.reason_code == AnalyticsAnswerFailureReasonCode.RESULT_SHAPE_MISMATCH
