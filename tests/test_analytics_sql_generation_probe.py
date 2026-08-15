import pytest

from app.analytics_sql_generation_probe import (
    ANALYTICS_SQL_PROBE_CASES,
    AnalyticsSqlProbeCase,
    print_candidate,
    select_probe_cases,
)
from app.schemas.analytics_query import (
    GroupByDimension,
    Metric,
    SortDirection,
    SourcePlatform,
    TargetStage,
)
from app.services.analytics_sql_generation_service import SqlGenerationCandidate


def test_probe_cases_cover_all_metrics_and_both_duration_targets() -> None:
    assert len(ANALYTICS_SQL_PROBE_CASES) == 8
    assert len({case.case_id for case in ANALYTICS_SQL_PROBE_CASES}) == 8
    assert all(case.chinese_name for case in ANALYTICS_SQL_PROBE_CASES)
    assert {case.intent.metric for case in ANALYTICS_SQL_PROBE_CASES} == set(Metric)

    duration_targets = {
        case.intent.target_stage
        for case in ANALYTICS_SQL_PROBE_CASES
        if case.intent.metric == Metric.FIRST_STAGE_REACH_DURATION
    }
    assert duration_targets == {
        TargetStage.WECHAT_ADDED,
        TargetStage.DEEP_CONSULTATION,
    }


def test_content_top3_case_covers_filter_grouping_and_ranking() -> None:
    case = select_probe_cases("new_lead_count_by_content_top3")[0]

    assert case.chinese_name == "小红书来源内容新增线索数前三名"
    assert case.intent.filters is not None
    assert case.intent.filters.source_platform == SourcePlatform.XIAOHONGSHU
    assert case.intent.group_by == GroupByDimension.SOURCE_CONTENT
    assert case.intent.ranking is not None
    assert case.intent.ranking.direction == SortDirection.DESC
    assert case.intent.ranking.limit == 3


def test_select_probe_cases_returns_all_or_one() -> None:
    assert select_probe_cases(None) == ANALYTICS_SQL_PROBE_CASES

    selected_cases = select_probe_cases("new_lead_count")

    assert len(selected_cases) == 1
    assert selected_cases[0].chinese_name == "新增线索数"


def test_select_probe_cases_rejects_unknown_code() -> None:
    with pytest.raises(ValueError, match="未知 SQL 生成案例编码：unknown"):
        select_probe_cases("unknown")


def test_print_candidate_marks_raw_sql_as_unvalidated(capsys) -> None:
    case: AnalyticsSqlProbeCase = ANALYTICS_SQL_PROBE_CASES[0]
    candidate = SqlGenerationCandidate(
        raw_sql="SELECT 1;",
        model_name="fake-model",
    )

    print_candidate(case, candidate)

    output = capsys.readouterr().out
    assert "中文含义：新增线索数" in output
    assert "实际响应模型：fake-model" in output
    assert "尚未经 U7 安全校验，不得执行" in output
    assert "SELECT 1;" in output
