from datetime import datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from typing import cast

from app.schemas.analytics_answer import (
    AnalyticsAnswerApplicability,
    AnalyticsAnswerDataSource,
    AnalyticsAnswerDecision,
    AnalyticsAnswerFailed,
    AnalyticsAnswerFailureReasonCode,
    AnalyticsAnswerSucceeded,
    AnalyticsSafeDataSource,
)
from app.schemas.analytics_query import (
    GroupByDimension,
    Metric,
    QueryIntent,
    SortDirection,
    SourcePlatform,
    TargetStage,
)
from app.schemas.analytics_query_execution import (
    AnalyticsQueryExecutionDecision,
    AnalyticsQueryResult,
    AnalyticsResultValue,
)
from app.services.analytics_metric_catalog import METRIC_DEFINITIONS

# 维度列映射
_DIMENSION_RESULT_COLUMNS: dict[GroupByDimension | None, tuple[str, ...]] = {
    None: tuple(),
    GroupByDimension.SOURCE_PLATFORM: ("source_platform",),
    GroupByDimension.SOURCE_CONTENT: (
        "source_content_id",
        "content_name",
        "platform",
        "published_at",
    ),
}

# 指标列映射
_METRIC_RESULT_COLUMNS: dict[Metric, tuple[str, ...]] = {
    Metric.NEW_LEAD_COUNT: ("new_lead_count",),
    Metric.CURRENT_STAGE_DISTRIBUTION: ("stage", "lead_count"),
    Metric.PROFESSIONAL_FOLLOW_UP_SUMMARY: (
        "total_count",
        "review_count",
        "review_rate",
    ),
    Metric.WECHAT_ADDED_CONVERSION_RATE: (
        "total_count",
        "converted_count",
        "conversion_rate",
    ),
    Metric.DEEP_CONSULTATION_CONVERSION_RATE: (
        "total_count",
        "converted_count",
        "conversion_rate",
    ),
    Metric.FIRST_STAGE_REACH_DURATION: (
        "total_count",
        "valid_sample_count",
        "median_duration",
    ),
}

# 阶段域，顺序固定
_STAGE_DOMAIN = (
    "level_one",
    "wechat_guided",
    "wechat_added",
    "deep_consultation",
)

_SOURCE_PLATFORM_VALUES = frozenset(platform.value for platform in SourcePlatform)

# 计数列
_COUNT_RESULT_COLUMNS = frozenset(
    {
        "new_lead_count",  # 新增线索数
        "lead_count",  # 某阶段的线索数
        "total_count",  # 批次线索总数
        "review_count",  # 专业复核线索数
        "converted_count",  # 已转化线索数
        "valid_sample_count",  # 推进用时有效样本数
    }
)

# 比例列
_RATE_RESULT_COLUMNS = frozenset(
    {
        "review_rate",  # 复核率
        "conversion_rate",  # 转化率
    }
)

# 中位用时列
_DURATION_RESULT_COLUMNS = frozenset(
    {
        "median_duration",  # 中位数用时
    }
)

_RATE_ABSOLUTE_TOLERANCE = Decimal("1e-18")

# 指标与“分子列、比例列”的映射
_RATE_VALUE_COLUMNS: dict[Metric, tuple[str, str]] = {
    Metric.PROFESSIONAL_FOLLOW_UP_SUMMARY: (
        "review_count",
        "review_rate",
    ),
    Metric.WECHAT_ADDED_CONVERSION_RATE: (
        "converted_count",
        "conversion_rate",
    ),
    Metric.DEEP_CONSULTATION_CONVERSION_RATE: (
        "converted_count",
        "conversion_rate",
    ),
}

_RANKING_VALUE_COLUMNS: dict[Metric, str] = {
    Metric.NEW_LEAD_COUNT: "new_lead_count",
    Metric.WECHAT_ADDED_CONVERSION_RATE: "conversion_rate",
    Metric.DEEP_CONSULTATION_CONVERSION_RATE: "conversion_rate",
    Metric.FIRST_STAGE_REACH_DURATION: "median_duration",
}

_DATA_SOURCE_DISPLAY_NAMES: dict[AnalyticsSafeDataSource, str] = {
    AnalyticsSafeDataSource.PUBLISHED_CONTENTS: "已发布内容安全分析视图",
    AnalyticsSafeDataSource.LEADS: "线索安全分析视图",
    AnalyticsSafeDataSource.LEAD_STAGE_EVENTS: "阶段事件安全分析视图",
}

_METRIC_BASE_DATA_SOURCES: dict[
    Metric,
    tuple[AnalyticsSafeDataSource, ...],
] = {
    Metric.NEW_LEAD_COUNT: (AnalyticsSafeDataSource.LEADS,),
    Metric.CURRENT_STAGE_DISTRIBUTION: (AnalyticsSafeDataSource.LEADS,),
    Metric.PROFESSIONAL_FOLLOW_UP_SUMMARY: (
        AnalyticsSafeDataSource.LEADS,
    ),
    Metric.WECHAT_ADDED_CONVERSION_RATE: (
        AnalyticsSafeDataSource.LEADS,
        AnalyticsSafeDataSource.LEAD_STAGE_EVENTS,
    ),
    Metric.DEEP_CONSULTATION_CONVERSION_RATE: (
        AnalyticsSafeDataSource.LEADS,
        AnalyticsSafeDataSource.LEAD_STAGE_EVENTS,
    ),
    Metric.FIRST_STAGE_REACH_DURATION: (
        AnalyticsSafeDataSource.LEADS,
        AnalyticsSafeDataSource.LEAD_STAGE_EVENTS,
    ),
}

_TARGET_STAGE_DISPLAY_NAMES: dict[TargetStage, tuple[str, str]] = {
    TargetStage.WECHAT_ADDED: ("加企微", "已添加企微"),
    TargetStage.DEEP_CONSULTATION: ("深度咨询", "深度咨询"),
}

_METRIC_BASE_NOTICES: dict[Metric, str] = {
    Metric.NEW_LEAD_COUNT: (
        "线索按首次建档时间归入批次，同一平台账号重复联系不重复计数。"
    ),
    Metric.CURRENT_STAGE_DISTRIBUTION: (
        "当前阶段是本次查询时点的快照，不代表历史时点状态。"
    ),
    Metric.PROFESSIONAL_FOLLOW_UP_SUMMARY: (
        "专业复核是运营分流标记，不代表已完成专业判断或医疗结论。"
    ),
    Metric.WECHAT_ADDED_CONVERSION_RATE: (
        "转化按线索建档批次归属，并累计观察至截止时点；只认明确阶段事件，不由当前阶段反推。"
    ),
    Metric.DEEP_CONSULTATION_CONVERSION_RATE: (
        "转化按线索建档批次归属，并累计观察至截止时点；只认明确阶段事件，不由当前阶段反推。"
    ),
    Metric.FIRST_STAGE_REACH_DURATION: (
        "中位数只使用已到达目标阶段的有效样本；未到达线索不按零用时计入。"
    ),
}

_PERCENT_QUANTUM = Decimal("0.01")
_SUMMARY_CONTENT_GROUP_LIMIT = 10

_SOURCE_PLATFORM_DISPLAY_NAMES: dict[str, str] = {
    SourcePlatform.XIAOHONGSHU.value: "小红书",
    SourcePlatform.DOUYIN.value: "抖音",
}

_STAGE_DISPLAY_NAMES: dict[str, str] = {
    "level_one": "一级线索",
    "wechat_guided": "已引导企微",
    "wechat_added": "已添加企微",
    "deep_consultation": "深度咨询",
}

_GROUP_BY_DISPLAY_NAMES: dict[GroupByDimension, str] = {
    GroupByDimension.SOURCE_PLATFORM: "来源平台",
    GroupByDimension.SOURCE_CONTENT: "来源内容",
}

_SORT_DIRECTION_DISPLAY_NAMES: dict[SortDirection, str] = {
    SortDirection.ASC: "升序",
    SortDirection.DESC: "降序",
}


def _target_stage_display_names(intent: QueryIntent) -> tuple[str, str]:
    """返回推进用时目标阶段的短名称和完整业务名称。"""
    target_stage = intent.target_stage
    if target_stage is None:
        raise ValueError("首次阶段推进用时缺少目标阶段")
    return _TARGET_STAGE_DISPLAY_NAMES[target_stage]


def _build_metric_name(intent: QueryIntent) -> str:
    """根据指标及目标阶段生成用户可读的展示名称。"""
    metric_definition = METRIC_DEFINITIONS[intent.metric]
    if intent.metric != Metric.FIRST_STAGE_REACH_DURATION:
        return metric_definition.display_name

    short_target_name, _ = _target_stage_display_names(intent)
    return f"首次{short_target_name}推进用时"


def _build_metric_definition(intent: QueryIntent) -> str:
    """根据共享语义目录和目标阶段生成用户可读的指标定义。"""
    metric_definition = METRIC_DEFINITIONS[intent.metric]
    if intent.metric != Metric.FIRST_STAGE_REACH_DURATION:
        return metric_definition.business_definition

    _, full_target_name = _target_stage_display_names(intent)
    return metric_definition.business_definition.replace(
        "指定目标阶段",
        f"“{full_target_name}”",
    )


def _build_data_sources(
        intent: QueryIntent,
) -> tuple[AnalyticsAnswerDataSource, ...]:
    """按指标基础对象和来源内容分组追加规则生成安全数据来源。"""
    safe_objects = _METRIC_BASE_DATA_SOURCES[intent.metric]
    if intent.group_by == GroupByDimension.SOURCE_CONTENT:
        safe_objects += (AnalyticsSafeDataSource.PUBLISHED_CONTENTS,)

    return tuple(
        AnalyticsAnswerDataSource(
            safe_object=safe_object,
            display_name=_DATA_SOURCE_DISPLAY_NAMES[safe_object],
        )
        for safe_object in safe_objects
    )


def _build_notices(
        intent: QueryIntent,
        applicability: AnalyticsAnswerApplicability,
) -> tuple[str, ...]:
    """组合指标、分组排名和适用性对应的固定边界提示。"""
    notices = [_METRIC_BASE_NOTICES[intent.metric]]

    if intent.group_by is not None and intent.ranking is None:
        notices.append("普通分组保留来源未知的有效线索。")

    if intent.ranking is not None:
        notices.append(
            "TopN 排除来源未知的分组，只表示当前筛选条件下的排序结果。"
        )
        if intent.metric in (
                Metric.WECHAT_ADDED_CONVERSION_RATE,
                Metric.DEEP_CONSULTATION_CONVERSION_RATE,
        ):
            notices.append("转化率 TopN 还会排除没有有效分母的分组。")
        elif intent.metric == Metric.FIRST_STAGE_REACH_DURATION:
            notices.append("推进用时 TopN 还会排除没有有效样本的分组。")

    if applicability == AnalyticsAnswerApplicability.PARTIALLY_APPLICABLE:
        if intent.metric == Metric.PROFESSIONAL_FOLLOW_UP_SUMMARY:
            notices.append("部分结果只包含有效数量事实，比例或部分分组不适用。")
        elif intent.metric in (
                Metric.WECHAT_ADDED_CONVERSION_RATE,
                Metric.DEEP_CONSULTATION_CONVERSION_RATE,
        ):
            notices.append("部分分组没有有效分母，对应转化率不适用。")
        elif intent.metric == Metric.FIRST_STAGE_REACH_DURATION:
            notices.append("部分分组没有有效样本，对应中位推进用时不适用。")

    if applicability == AnalyticsAnswerApplicability.NOT_APPLICABLE:
        if intent.metric == Metric.PROFESSIONAL_FOLLOW_UP_SUMMARY:
            notices.append("当前分组结果没有可解释的数据行。")
        elif intent.metric in (
                Metric.WECHAT_ADDED_CONVERSION_RATE,
                Metric.DEEP_CONSULTATION_CONVERSION_RATE,
        ):
            notices.append("当前结果没有有效分母，转化率不适用。")
        elif intent.metric == Metric.FIRST_STAGE_REACH_DURATION:
            notices.append("当前结果没有有效样本，中位推进用时不适用。")

    return tuple(notices)


def _format_datetime(value: datetime) -> str:
    """把带时区时间格式化为保留秒和 UTC 偏移的稳定文本。"""
    return value.isoformat(sep=" ", timespec="seconds")


def _format_decimal(value: Decimal) -> str:
    """把十进制数格式化为不带无意义末尾零的普通小数。"""
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


def _format_percentage(value: Decimal | None) -> str:
    """把比例格式化为最多两位小数的百分比或不适用。"""
    if value is None:
        return "不适用"
    percentage = (value * Decimal(100)).quantize(
        _PERCENT_QUANTUM,
        rounding=ROUND_HALF_UP,
    )
    return f"{_format_decimal(percentage)}%"


def _format_duration(value: timedelta | None) -> str:
    """把非负用时格式化为天、小时、分钟和秒的中文组合。"""
    if value is None:
        return "不适用"

    hours, remaining_seconds = divmod(value.seconds, 3600)
    minutes, seconds = divmod(remaining_seconds, 60)
    second_value = (
            Decimal(seconds)
            + Decimal(value.microseconds) / Decimal(1_000_000)
    )
    parts: list[str] = []
    if value.days:
        parts.append(f"{value.days}天")
    if hours:
        parts.append(f"{hours}小时")
    if minutes:
        parts.append(f"{minutes}分钟")
    if second_value or not parts:
        parts.append(f"{_format_decimal(second_value)}秒")
    return "".join(parts)


def _format_query_scope(intent: QueryIntent) -> str:
    """格式化批次左闭右开范围和可选来源平台筛选。"""
    scope = (
        "批次时间范围为 "
        f"[{_format_datetime(intent.cohort_start_at)}, "
        f"{_format_datetime(intent.cohort_end_at)})"
    )
    source_platform = (
        intent.filters.source_platform
        if intent.filters is not None
        else None
    )
    if source_platform is not None:
        scope += (
            "，来源平台筛选为“"
            f"{_SOURCE_PLATFORM_DISPLAY_NAMES[source_platform.value]}”"
        )
    return scope


def _format_metric_time_context(
        intent: QueryIntent,
        request_at: datetime,
) -> str | None:
    """返回当前快照或累计指标必须展示的时间上下文。"""
    if intent.metric == Metric.CURRENT_STAGE_DISTRIBUTION:
        return f"查询时点为 {_format_datetime(request_at)}"
    if intent.metric in (
            Metric.WECHAT_ADDED_CONVERSION_RATE,
            Metric.DEEP_CONSULTATION_CONVERSION_RATE,
            Metric.FIRST_STAGE_REACH_DURATION,
    ):
        observation_end_at = intent.observation_end_at
        if observation_end_at is None:
            raise ValueError("累计指标缺少观察截止时点")
        return f"观察截止时点为 {_format_datetime(observation_end_at)}"
    return None


def _format_dimension_label(
        group_by: GroupByDimension,
        row: dict[str, AnalyticsResultValue],
) -> str:
    """把来源平台或来源内容识别字段格式化为用户可读标签。"""
    if group_by == GroupByDimension.SOURCE_PLATFORM:
        source_platform = cast(str | None, row["source_platform"])
        if source_platform is None:
            return "来源平台未知"
        return _SOURCE_PLATFORM_DISPLAY_NAMES[source_platform]

    source_content_id = cast(str | None, row["source_content_id"])
    if source_content_id is None:
        return "来源内容未知"

    content_name = cast(str, row["content_name"])
    platform = cast(str, row["platform"])
    published_at = cast(datetime, row["published_at"])
    return (
        f"{content_name}（{_SOURCE_PLATFORM_DISPLAY_NAMES[platform]}，"
        f"发布于 {_format_datetime(published_at)}，ID：{source_content_id}）"
    )


def _summary_rows(
        intent: QueryIntent,
        result: AnalyticsQueryResult,
) -> tuple[tuple[dict[str, AnalyticsResultValue], ...], bool]:
    """为摘要生成稳定分组副本，并限制普通内容分组展示数量。"""
    if intent.group_by is None or intent.ranking is not None:
        return result.rows, False

    key_column = _dimension_key_column(intent.group_by)
    rows = tuple(sorted(
        result.rows,
        key=lambda row: (
            row[key_column] is None,
            cast(str | None, row[key_column]) or "",
        ),
    ))
    if intent.group_by != GroupByDimension.SOURCE_CONTENT:
        return rows, False
    return (
        rows[:_SUMMARY_CONTENT_GROUP_LIMIT],
        len(rows) > _SUMMARY_CONTENT_GROUP_LIMIT,
    )


def _format_stage_distribution_rows(
        rows: tuple[dict[str, AnalyticsResultValue], ...],
) -> str:
    """把固定四阶段行格式化为中文数量列表。"""
    return "、".join(
        f"{_STAGE_DISPLAY_NAMES[cast(str, row['stage'])]}"
        f"{cast(int, row['lead_count'])}条"
        for row in rows
    )


def _format_metric_row(
        intent: QueryIntent,
        row: dict[str, AnalyticsResultValue],
) -> str:
    """把非阶段指标的单行事实格式化为中文短句。"""
    metric = intent.metric
    if metric == Metric.NEW_LEAD_COUNT:
        return f"新增线索{cast(int, row['new_lead_count'])}条"

    if metric == Metric.PROFESSIONAL_FOLLOW_UP_SUMMARY:
        total_count = cast(int, row["total_count"])
        review_count = cast(int, row["review_count"])
        review_rate = cast(Decimal | None, row["review_rate"])
        rate_text = _format_percentage(review_rate)
        rate_phrase = (
            "专业复核比例不适用"
            if review_rate is None
            else f"专业复核比例{rate_text}"
        )
        return (
            f"批次线索{total_count}条、需要专业复核{review_count}条、"
            f"{rate_phrase}"
        )

    if metric in (
            Metric.WECHAT_ADDED_CONVERSION_RATE,
            Metric.DEEP_CONSULTATION_CONVERSION_RATE,
    ):
        total_count = cast(int, row["total_count"])
        converted_count = cast(int, row["converted_count"])
        conversion_rate = cast(Decimal | None, row["conversion_rate"])
        converted_label = (
            "已添加企微"
            if metric == Metric.WECHAT_ADDED_CONVERSION_RATE
            else "已进入深度咨询"
        )
        rate_phrase = (
            "转化率不适用"
            if conversion_rate is None
            else f"转化率{_format_percentage(conversion_rate)}"
        )
        return (
            f"批次线索{total_count}条、{converted_label}{converted_count}条、"
            f"{rate_phrase}"
        )

    if metric == Metric.FIRST_STAGE_REACH_DURATION:
        total_count = cast(int, row["total_count"])
        valid_sample_count = cast(int, row["valid_sample_count"])
        median_duration = cast(timedelta | None, row["median_duration"])
        duration_phrase = (
            "中位推进用时不适用"
            if median_duration is None
            else f"中位推进用时{_format_duration(median_duration)}"
        )
        return (
            f"批次线索{total_count}条、有效样本{valid_sample_count}条、"
            f"{duration_phrase}"
        )

    raise ValueError(f"当前指标不使用单行摘要：{metric}")


def _summary_context(intent: QueryIntent, request_at: datetime) -> str:
    """组合批次、筛选以及指标所需的快照或观察时间。"""
    parts = [_format_query_scope(intent)]
    time_context = _format_metric_time_context(intent, request_at)
    if time_context is not None:
        parts.append(time_context)
    return "；".join(parts)


def _build_ungrouped_summary(
        intent: QueryIntent,
        result: AnalyticsQueryResult,
        request_at: datetime,
) -> str:
    """生成未分组指标的确定性摘要。"""
    context = _summary_context(intent, request_at)
    if intent.metric == Metric.CURRENT_STAGE_DISTRIBUTION:
        stage_text = _format_stage_distribution_rows(result.rows)
        return f"{context}；当前阶段分布为：{stage_text}。"

    return f"{context}；{_format_metric_row(intent, result.rows[0])}。"


def _stage_group_entries(
        intent: QueryIntent,
        result: AnalyticsQueryResult,
) -> tuple[tuple[str, ...], int, bool]:
    """按稳定维度键组织阶段分布摘要，并限制普通内容组数量。"""
    group_by = intent.group_by
    if group_by is None:
        raise ValueError("阶段分组摘要缺少分组维度")

    key_column = _dimension_key_column(group_by)
    rows_by_key: dict[object, list[dict[str, AnalyticsResultValue]]] = {}
    for row in result.rows:
        rows_by_key.setdefault(row[key_column], []).append(row)

    ordered_keys = tuple(sorted(
        rows_by_key,
        key=lambda key: (key is None, cast(str | None, key) or ""),
    ))
    group_count = len(ordered_keys)
    truncated = (
            group_by == GroupByDimension.SOURCE_CONTENT
            and group_count > _SUMMARY_CONTENT_GROUP_LIMIT
    )
    displayed_keys = (
        ordered_keys[:_SUMMARY_CONTENT_GROUP_LIMIT]
        if truncated
        else ordered_keys
    )
    entries = tuple(
        (
            f"{_format_dimension_label(group_by, rows_by_key[key][0])}："
            f"{_format_stage_distribution_rows(tuple(rows_by_key[key]))}"
        )
        for key in displayed_keys
    )
    return entries, group_count, truncated


def _build_grouped_summary(
        intent: QueryIntent,
        result: AnalyticsQueryResult,
        request_at: datetime,
) -> str:
    """生成普通分组或 TopN 指标的确定性摘要。"""
    group_by = intent.group_by
    if group_by is None:
        raise ValueError("分组摘要缺少分组维度")

    context = _summary_context(intent, request_at)
    dimension_name = _GROUP_BY_DISPLAY_NAMES[group_by]
    if not result.rows:
        if intent.ranking is not None:
            return f"{context}；按{dimension_name}排名没有返回可进入排名的分组。"
        return f"{context}；按{dimension_name}分组没有返回结果。"

    if intent.metric == Metric.CURRENT_STAGE_DISTRIBUTION:
        entries, group_count, truncated = _stage_group_entries(intent, result)
    else:
        rows, truncated = _summary_rows(intent, result)
        group_count = result.row_count
        entries = tuple(
            (
                f"{_format_dimension_label(group_by, row)}："
                f"{_format_metric_row(intent, row)}"
            )
            for row in rows
        )

    if intent.ranking is not None:
        direction_name = _SORT_DIRECTION_DISPLAY_NAMES[
            intent.ranking.direction
        ]
        header = (
            f"按{dimension_name}分组并按{_build_metric_name(intent)}"
            f"{direction_name}返回{len(entries)}项"
        )
    else:
        header = f"按{dimension_name}分组共返回{group_count}组"

    summary = f"{context}；{header}：{'；'.join(entries)}。"
    if truncated:
        summary += (
            f"摘要按稳定键展示前{_SUMMARY_CONTENT_GROUP_LIMIT}组，"
            f"完整{group_count}组保留在结构化结果中。"
        )
    return summary


def _build_summary(
        intent: QueryIntent,
        result: AnalyticsQueryResult,
        request_at: datetime,
) -> str:
    """根据查询形状生成只引用已验证事实的确定性中文摘要。"""
    if intent.group_by is None:
        return _build_ungrouped_summary(intent, result, request_at)
    return _build_grouped_summary(intent, result, request_at)


def _expected_result_columns(intent: QueryIntent) -> tuple[str, ...]:
    """根据已验证意图组合维度列前缀和指标列。"""
    dimension_result_columns = _DIMENSION_RESULT_COLUMNS[intent.group_by]
    metric_result_columns = _METRIC_RESULT_COLUMNS[intent.metric]
    return dimension_result_columns + metric_result_columns


def _has_expected_result_columns(
        intent: QueryIntent,
        result: AnalyticsQueryResult,
) -> bool:
    """判断数据库返回列及顺序是否符合当前意图。"""
    return result.columns == _expected_result_columns(intent)


def _has_expected_result_row_count(
        intent: QueryIntent,
        result: AnalyticsQueryResult,
) -> bool:
    """判断结果行数是否符合未分组、分组或 TopN 意图。"""
    metric = intent.metric
    group_by = intent.group_by
    ranking = intent.ranking
    row_count = result.row_count

    # 未分组当前阶段分布：必须为 4 行
    if group_by is None and metric == Metric.CURRENT_STAGE_DISTRIBUTION:
        return row_count == 4

    # 其他未分组指标：必须为 1 行
    if group_by is None and metric != Metric.CURRENT_STAGE_DISTRIBUTION:
        return row_count == 1

    # 分组当前阶段分布：行数必须是 4 的倍数，0 行也合法；
    if group_by is not None and metric == Metric.CURRENT_STAGE_DISTRIBUTION:
        return row_count % 4 == 0

    # 带排名的其他分组：行数不得超过 ranking.limit
    if ranking is not None:
        return row_count <= ranking.limit

    return True


def _has_expected_ungrouped_stage_domain(
        result: AnalyticsQueryResult,
) -> bool:
    """判断未分组阶段分布是否完整遵循固定阶段顺序。"""
    return tuple(
        row["stage"]
        for row in result.rows
    ) == _STAGE_DOMAIN


def _dimension_key_column(group_by: GroupByDimension) -> str:
    """返回分组维度用于识别唯一分组的稳定键列。"""
    if group_by == GroupByDimension.SOURCE_PLATFORM:
        return "source_platform"
    return "source_content_id"


def _is_aware_datetime(value: object) -> bool:
    """判断结果值是否为包含有效时区偏移的时间。"""
    return (
            isinstance(value, datetime)
            and value.tzinfo is not None
            and value.utcoffset() is not None
    )


def _has_expected_dimension_values(
        intent: QueryIntent,
        result: AnalyticsQueryResult,
) -> bool:
    """校验分组维度的值、内容识别信息和 TopN 非空键。"""
    group_by = intent.group_by
    if group_by is None:
        return True

    key_column = _dimension_key_column(group_by)
    for row in result.rows:
        dimension_key = row[key_column]
        if intent.ranking is not None and dimension_key is None:
            return False

        if group_by == GroupByDimension.SOURCE_PLATFORM:
            if dimension_key is not None and dimension_key not in _SOURCE_PLATFORM_VALUES:
                return False
            continue

        content_name = row["content_name"]
        platform = row["platform"]
        published_at = row["published_at"]
        if dimension_key is None:
            if any(
                    value is not None
                    for value in (content_name, platform, published_at)
            ):
                return False
            continue

        if not isinstance(dimension_key, str) or not dimension_key.strip():
            return False
        if not isinstance(content_name, str) or not content_name.strip():
            return False
        if platform not in _SOURCE_PLATFORM_VALUES:
            return False
        if not _is_aware_datetime(published_at):
            return False

    return True


def _has_unique_group_keys(
        intent: QueryIntent,
        result: AnalyticsQueryResult,
) -> bool:
    """校验非阶段分布的分组结果每个稳定键只出现一次。"""
    group_by = intent.group_by
    if group_by is None or intent.metric == Metric.CURRENT_STAGE_DISTRIBUTION:
        return True

    key_column = _dimension_key_column(group_by)
    group_keys = tuple(row[key_column] for row in result.rows)
    return len(set(group_keys)) == len(group_keys)


def _has_expected_grouped_stage_domains(
        intent: QueryIntent,
        result: AnalyticsQueryResult,
) -> bool:
    """校验每个分组都具有顺序固定的四阶段及一致维度信息。"""
    group_by = intent.group_by
    if group_by is None or intent.metric != Metric.CURRENT_STAGE_DISTRIBUTION:
        return True

    dimension_columns = _DIMENSION_RESULT_COLUMNS[group_by]
    key_column = _dimension_key_column(group_by)
    dimension_by_key: dict[object, tuple[object, ...]] = {}
    stages_by_key: dict[object, list[object]] = {}

    for row in result.rows:
        group_key = row[key_column]
        dimension_values = tuple(row[column] for column in dimension_columns)
        previous_dimension_values = dimension_by_key.setdefault(
            group_key,
            dimension_values,
        )
        if previous_dimension_values != dimension_values:
            return False
        stages_by_key.setdefault(group_key, []).append(row["stage"])

    return all(
        tuple(stages) == _STAGE_DOMAIN
        for stages in stages_by_key.values()
    )


def _has_expected_ranking_order(
        intent: QueryIntent,
        result: AnalyticsQueryResult,
) -> bool:
    """校验 TopN 排名值非空、方向正确且并列稳定键升序。"""
    ranking = intent.ranking
    group_by = intent.group_by
    if ranking is None:
        return True
    if group_by is None:
        return False

    ranking_column = _RANKING_VALUE_COLUMNS.get(intent.metric)
    if ranking_column is None:
        return False

    key_column = _dimension_key_column(group_by)
    if any(row[ranking_column] is None for row in result.rows):
        return False

    for previous_row, current_row in zip(result.rows, result.rows[1:]):
        previous_value = cast(
            int | Decimal | timedelta,
            previous_row[ranking_column],
        )
        current_value = cast(
            int | Decimal | timedelta,
            current_row[ranking_column],
        )
        if (
                ranking.direction == SortDirection.ASC
                and previous_value > current_value
        ):
            return False
        if (
                ranking.direction == SortDirection.DESC
                and previous_value < current_value
        ):
            return False
        if (
                previous_value == current_value
                and cast(str, previous_row[key_column])
                > cast(str, current_row[key_column])
        ):
            return False

    return True


def _has_expected_result_shape(
        intent: QueryIntent,
        result: AnalyticsQueryResult,
) -> bool:
    """按列、行数、维度键和阶段域顺序校验完整结果形状。"""
    if not _has_expected_result_columns(intent, result):
        return False
    if not _has_expected_result_row_count(intent, result):
        return False
    if not _has_expected_dimension_values(intent, result):
        return False
    if not _has_expected_metric_value_types(intent, result):
        return False
    if not _has_expected_ranking_order(intent, result):
        return False

    if intent.group_by is None:
        return (
                intent.metric != Metric.CURRENT_STAGE_DISTRIBUTION
                or _has_expected_ungrouped_stage_domain(result)
        )

    if intent.metric == Metric.CURRENT_STAGE_DISTRIBUTION:
        return _has_expected_grouped_stage_domains(intent, result)
    return _has_unique_group_keys(intent, result)


def _has_expected_metric_value_types(
        intent: QueryIntent,
        result: AnalyticsQueryResult,
) -> bool:
    """校验当前指标每个结果单元格是否符合预期类型。"""
    for row in result.rows:
        for column in _METRIC_RESULT_COLUMNS[intent.metric]:
            value = row[column]
            # 计数列
            if column in _COUNT_RESULT_COLUMNS and type(value) is not int:
                return False
            # 比例列
            if column in _RATE_RESULT_COLUMNS and not (
                    value is None or isinstance(value, Decimal)
            ):
                return False
            # 中位用时列
            if column in _DURATION_RESULT_COLUMNS and not (
                    value is None or isinstance(value, timedelta)
            ):
                return False
    return True


def _has_consistent_count_values(
        intent: QueryIntent,
        result: AnalyticsQueryResult,
) -> bool:
    """校验计数非负且指标子集计数不超过批次总数。"""
    metric = intent.metric
    # 计数列
    count_columns = tuple(
        column
        for column in _METRIC_RESULT_COLUMNS[metric]
        if column in _COUNT_RESULT_COLUMNS
    )
    # 对每一行数据做判断
    for row in result.rows:
        for column in count_columns:
            value = cast(int, row[column])
            # 所有计数都必须 value >= 0
            if value < 0:
                return False

        # 专业复核：review_count <= total_count
        if (
                metric == Metric.PROFESSIONAL_FOLLOW_UP_SUMMARY
                and cast(int, row["review_count"]) > cast(int, row["total_count"])
        ):
            return False
        # 两项转化率：converted_count <= total_count
        if (
                metric in (
                Metric.DEEP_CONSULTATION_CONVERSION_RATE,
                Metric.WECHAT_ADDED_CONVERSION_RATE,
        )
                and cast(int, row["converted_count"]) > cast(int, row["total_count"])
        ):
            return False

        # 首次推进用时：valid_sample_count <= total_count
        if (
                metric == Metric.FIRST_STAGE_REACH_DURATION
                and cast(int, row["valid_sample_count"]) > cast(int, row["total_count"])
        ):
            return False
    return True


def _has_consistent_rate_value(
        row: dict[str, AnalyticsResultValue],
        numerator_column: str,
        rate_column: str,
) -> bool:
    """校验单行比例的空分母、有限范围及分子分母一致性。"""
    total_count = cast(int, row["total_count"])
    numerator = cast(int, row[numerator_column])
    rate = cast(Decimal | None, row[rate_column])
    if total_count == 0:
        if rate is not None:
            return False
    if total_count > 0:
        if rate is None:
            return False
        if not rate.is_finite():
            return False
        if not Decimal(0) <= rate <= Decimal(1):
            return False
        expected_rate = Decimal(numerator) / Decimal(total_count)
        if abs(expected_rate - rate) > _RATE_ABSOLUTE_TOLERANCE:
            return False
    return True


def _has_consistent_rate_values(
        intent: QueryIntent,
        result: AnalyticsQueryResult,
) -> bool:
    """按指标映射校验全部结果行的比例值一致性。"""
    metric = intent.metric

    # 当前指标不涉及比例时直接返回 True
    if metric not in _RATE_VALUE_COLUMNS:
        return True

    # 涉及比例时，检查每一行，只有所有行都合法才返回 True
    numerator_column, rate_column = _RATE_VALUE_COLUMNS[metric]
    return all(
        _has_consistent_rate_value(row, numerator_column, rate_column)
        for row in result.rows
    )


def _has_consistent_duration_values(
        intent: QueryIntent,
        result: AnalyticsQueryResult,
) -> bool:
    """校验首次推进用时的有效样本、空值关系和非负边界。"""
    metric = intent.metric

    # 不是 FIRST_STAGE_REACH_DURATION 时返回 True。
    if metric != Metric.FIRST_STAGE_REACH_DURATION:
        return True

    for row in result.rows:
        valid_sample_count = cast(int, row["valid_sample_count"])
        median_duration = cast(timedelta | None, row["median_duration"])

        # 有效样本为 0 时，中位数必须为 None
        if valid_sample_count == 0:
            if median_duration is not None:
                return False

        # 有效样本大于 0 时，中位数必须存在且不小于 timedelta(0)
        if valid_sample_count > 0:
            if median_duration is None or median_duration < timedelta(0):
                return False

    return True


def _has_consistent_result_values(
        intent: QueryIntent,
        result: AnalyticsQueryResult,
) -> bool:
    """按依赖顺序组合计数、比例和用时数值一致性校验。"""
    return (
            _has_consistent_count_values(intent, result)
            and _has_consistent_rate_values(intent, result)
            and _has_consistent_duration_values(intent, result)
    )


def _determine_applicability(
        intent: QueryIntent,
        result: AnalyticsQueryResult,
) -> AnalyticsAnswerApplicability:
    """根据指标计算基础在各结果行中的存在情况判定适用程度。"""
    metric = intent.metric

    # 计数与阶段快照本身始终有意义，包括全零和分组空结果。
    if metric in (Metric.NEW_LEAD_COUNT, Metric.CURRENT_STAGE_DISTRIBUTION):
        return AnalyticsAnswerApplicability.APPLICABLE

    # 其余三个派生指标在分组完全无行时没有计算基础。
    if not result.rows:
        return AnalyticsAnswerApplicability.NOT_APPLICABLE

    # 专业复核即使分母为零仍保留有效数量事实，因此属于部分适用。
    if metric == Metric.PROFESSIONAL_FOLLOW_UP_SUMMARY:
        total_counts = tuple(
            cast(int, row["total_count"])
            for row in result.rows
        )
        if all(
                total_count > 0
                for total_count in total_counts
        ):
            return AnalyticsAnswerApplicability.APPLICABLE
        return AnalyticsAnswerApplicability.PARTIALLY_APPLICABLE

    if metric in (
            Metric.WECHAT_ADDED_CONVERSION_RATE,
            Metric.DEEP_CONSULTATION_CONVERSION_RATE,
    ):
        total_counts = tuple(
            cast(int, row["total_count"])
            for row in result.rows
        )
        if all(
                total_count == 0
                for total_count in total_counts
        ):
            return AnalyticsAnswerApplicability.NOT_APPLICABLE
        if all(
                total_count > 0
                for total_count in total_counts
        ):
            return AnalyticsAnswerApplicability.APPLICABLE
        return AnalyticsAnswerApplicability.PARTIALLY_APPLICABLE

    if metric == Metric.FIRST_STAGE_REACH_DURATION:
        valid_sample_counts = tuple(
            cast(int, row["valid_sample_count"])
            for row in result.rows
        )
        if all(
                valid_sample_count == 0
                for valid_sample_count in valid_sample_counts
        ):
            return AnalyticsAnswerApplicability.NOT_APPLICABLE
        if all(
                valid_sample_count > 0
                for valid_sample_count in valid_sample_counts
        ):
            return AnalyticsAnswerApplicability.APPLICABLE
        return AnalyticsAnswerApplicability.PARTIALLY_APPLICABLE

    raise ValueError(f"不支持的指标：{metric}")


def build_analytics_answer(
        intent: QueryIntent,
        execution: AnalyticsQueryExecutionDecision,
        request_at: datetime,
) -> AnalyticsAnswerDecision:
    """把 U8 执行决策转换为经过形状和值校验的确定性业务回答。"""
    # 查询执行失败
    if execution.status == "failed":
        return AnalyticsAnswerFailed(
            status="failed",
            reason_code=AnalyticsAnswerFailureReasonCode.EXECUTION_FAILED,
            message="查询未能完成，无法形成数据回答。",
            request_at=request_at,
            query_intent=intent,
            execution_reason_code=execution.reason_code,
        )

    # 查询执行成功
    result = execution.result
    # 结果形状失败（结果结构与指标不匹配）
    if not _has_expected_result_shape(intent, result):
        return AnalyticsAnswerFailed(
            status="failed",
            reason_code=AnalyticsAnswerFailureReasonCode.RESULT_SHAPE_MISMATCH,
            message="查询结果结构与指标合同不一致，无法安全解释。",
            request_at=request_at,
            query_intent=intent,
        )
    # 数值一致性失败（结果值语义不一致）
    if not _has_consistent_result_values(intent, result):
        return AnalyticsAnswerFailed(
            status="failed",
            reason_code=AnalyticsAnswerFailureReasonCode.RESULT_VALUE_INCONSISTENT,
            message="查询结果数值违反指标合同，无法安全解释。",
            request_at=request_at,
            query_intent=intent,
        )
    # 成功回答，计算适用性
    applicability = _determine_applicability(intent, result)
    return AnalyticsAnswerSucceeded(
        status="answered",
        applicability=applicability,
        request_at=request_at,
        query_intent=intent,
        metric_name=_build_metric_name(intent),
        metric_definition=_build_metric_definition(intent),
        summary=_build_summary(intent, result, request_at),
        result=result,
        data_sources=_build_data_sources(intent),
        notices=_build_notices(intent, applicability),
    )
