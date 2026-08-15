import argparse
import os
from dataclasses import dataclass
from datetime import datetime

from app.core.deepseek import get_deepseek_client
from app.schemas.analytics_query import (
    GroupByDimension,
    Metric,
    QueryFilters,
    QueryIntent,
    RankingSpec,
    SortDirection,
    SourcePlatform,
    TargetStage,
)
from app.services.analytics_sql_generation_service import (
    SqlGenerationCandidate,
    generate_sql_candidate,
)


COHORT_START_AT = datetime.fromisoformat("2026-07-01T00:00:00+08:00")
COHORT_END_AT = datetime.fromisoformat("2026-08-01T00:00:00+08:00")
OBSERVATION_END_AT = datetime.fromisoformat("2026-09-01T00:00:00+08:00")


@dataclass(frozen=True)
class AnalyticsSqlProbeCase:
    """定义一条真实模型 SQL 生成案例及其中文识别信息。"""

    case_id: str
    chinese_name: str
    intent: QueryIntent


ANALYTICS_SQL_PROBE_CASES = (
    AnalyticsSqlProbeCase(
        case_id="new_lead_count",
        chinese_name="新增线索数",
        intent=QueryIntent(
            metric=Metric.NEW_LEAD_COUNT,
            cohort_start_at=COHORT_START_AT,
            cohort_end_at=COHORT_END_AT,
        ),
    ),
    AnalyticsSqlProbeCase(
        case_id="new_lead_count_by_content_top3",
        chinese_name="小红书来源内容新增线索数前三名",
        intent=QueryIntent(
            metric=Metric.NEW_LEAD_COUNT,
            cohort_start_at=COHORT_START_AT,
            cohort_end_at=COHORT_END_AT,
            filters=QueryFilters(source_platform=SourcePlatform.XIAOHONGSHU),
            group_by=GroupByDimension.SOURCE_CONTENT,
            ranking=RankingSpec(direction=SortDirection.DESC, limit=3),
        ),
    ),
    AnalyticsSqlProbeCase(
        case_id="current_stage_distribution",
        chinese_name="当前阶段分布",
        intent=QueryIntent(
            metric=Metric.CURRENT_STAGE_DISTRIBUTION,
            cohort_start_at=COHORT_START_AT,
            cohort_end_at=COHORT_END_AT,
        ),
    ),
    AnalyticsSqlProbeCase(
        case_id="professional_follow_up_summary",
        chinese_name="专业复核数量与比例",
        intent=QueryIntent(
            metric=Metric.PROFESSIONAL_FOLLOW_UP_SUMMARY,
            cohort_start_at=COHORT_START_AT,
            cohort_end_at=COHORT_END_AT,
        ),
    ),
    AnalyticsSqlProbeCase(
        case_id="wechat_added_conversion_rate",
        chinese_name="加企微转化率",
        intent=QueryIntent(
            metric=Metric.WECHAT_ADDED_CONVERSION_RATE,
            cohort_start_at=COHORT_START_AT,
            cohort_end_at=COHORT_END_AT,
            observation_end_at=OBSERVATION_END_AT,
        ),
    ),
    AnalyticsSqlProbeCase(
        case_id="deep_consultation_conversion_rate",
        chinese_name="深度咨询转化率",
        intent=QueryIntent(
            metric=Metric.DEEP_CONSULTATION_CONVERSION_RATE,
            cohort_start_at=COHORT_START_AT,
            cohort_end_at=COHORT_END_AT,
            observation_end_at=OBSERVATION_END_AT,
        ),
    ),
    AnalyticsSqlProbeCase(
        case_id="first_wechat_added_duration",
        chinese_name="首次加企微推进用时",
        intent=QueryIntent(
            metric=Metric.FIRST_STAGE_REACH_DURATION,
            cohort_start_at=COHORT_START_AT,
            cohort_end_at=COHORT_END_AT,
            observation_end_at=OBSERVATION_END_AT,
            target_stage=TargetStage.WECHAT_ADDED,
        ),
    ),
    AnalyticsSqlProbeCase(
        case_id="first_deep_consultation_duration",
        chinese_name="首次深度咨询推进用时",
        intent=QueryIntent(
            metric=Metric.FIRST_STAGE_REACH_DURATION,
            cohort_start_at=COHORT_START_AT,
            cohort_end_at=COHORT_END_AT,
            observation_end_at=OBSERVATION_END_AT,
            target_stage=TargetStage.DEEP_CONSULTATION,
        ),
    ),
)


def select_probe_cases(case_id: str | None) -> tuple[AnalyticsSqlProbeCase, ...]:
    """按可选案例编码筛选 probe；未指定时返回全部八条案例。"""
    if case_id is None:
        return ANALYTICS_SQL_PROBE_CASES

    selected_cases = tuple(
        case for case in ANALYTICS_SQL_PROBE_CASES if case.case_id == case_id
    )
    if not selected_cases:
        raise ValueError(f"未知 SQL 生成案例编码：{case_id}")
    return selected_cases


def print_candidate(
    case: AnalyticsSqlProbeCase,
    candidate: SqlGenerationCandidate,
) -> None:
    """打印案例含义、结构化意图和未经校验的原始 SQL 候选。"""
    print("=" * 80)
    print(f"案例编码：{case.case_id}")
    print(f"中文含义：{case.chinese_name}")
    print("结构化查询意图：")
    print(case.intent.model_dump_json(indent=2))
    print(f"实际响应模型：{candidate.model_name}")
    print("原始 SQL 候选（尚未经 U7 安全校验，不得执行）：")
    print(candidate.raw_sql)


def main() -> None:
    """运行选定真实生成案例，只打印候选而不连接或查询数据库。"""
    parser = argparse.ArgumentParser(
        description="生成智能问数原始 SQL 候选；本 probe 不执行 SQL。",
    )
    parser.add_argument(
        "--case-id",
        choices=[case.case_id for case in ANALYTICS_SQL_PROBE_CASES],
        help="只运行指定案例；不传时依次运行全部八条案例。",
    )
    args = parser.parse_args()

    client = get_deepseek_client()
    model_name = os.getenv("DEEPSEEK_MODEL", "deepseek-v4-flash")
    for case in select_probe_cases(args.case_id):
        candidate = generate_sql_candidate(
            intent=case.intent,
            client=client,
            model_name=model_name,
        )
        print_candidate(case, candidate)


if __name__ == "__main__":
    main()
