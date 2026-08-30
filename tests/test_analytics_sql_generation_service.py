import json
import re
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.core.model_observability import ModelCallStage
from app.schemas.analytics_query import (
    GroupByDimension,
    Metric,
    QueryFilters,
    QueryIntent,
    RankingSpec,
    SortDirection,
    SourcePlatform,
)
from app.services.analytics_metric_catalog import METRIC_DEFINITIONS
from app.services import analytics_sql_generation_service
from app.services.analytics_sql_generation_service import (
    METRIC_SEMANTIC_CONTEXTS,
    build_dimension_semantic_context,
    build_metric_semantic_context,
    build_safe_schema_context,
    build_sql_generation_messages,
    build_sql_generation_system_prompt,
    build_sql_generation_user_prompt,
    generate_sql_candidate,
)


def build_new_lead_count_intent() -> QueryIntent:
    """构造包含过滤、来源内容分组和 Top3 排名的已校验新增线索数意图。"""
    return QueryIntent(
        metric=Metric.NEW_LEAD_COUNT,
        cohort_start_at=datetime.fromisoformat("2026-07-01T00:00:00+08:00"),
        cohort_end_at=datetime.fromisoformat("2026-08-01T00:00:00+08:00"),
        filters=QueryFilters(source_platform=SourcePlatform.XIAOHONGSHU),
        group_by=GroupByDimension.SOURCE_CONTENT,
        ranking=RankingSpec(direction=SortDirection.DESC, limit=3),
    )


def test_new_lead_count_metric_semantics_are_structured_json() -> None:
    metric_context = json.loads(
        build_metric_semantic_context(Metric.NEW_LEAD_COUNT)
    )

    assert METRIC_SEMANTIC_CONTEXTS[Metric.NEW_LEAD_COUNT].chinese_name == (
        "新增线索数"
    )
    assert metric_context["chinese_name"] == "新增线索数"
    assert "count(distinct lead_id)" in " ".join(
        metric_context["calculation_rules"]
    )
    assert "analytics_safe.leads（始终使用）" in metric_context[
        "required_views"
    ]
    assert metric_context["result_columns"] == {
        "new_lead_count": "新增线索数"
    }


def test_all_six_metrics_have_audited_semantic_contexts() -> None:
    assert set(METRIC_SEMANTIC_CONTEXTS) == set(Metric)


def test_sql_generation_reuses_shared_metric_names_and_definitions() -> None:
    """SQL 生成与结果解释共同引用同一份指标展示语义。"""
    assert set(METRIC_DEFINITIONS) == set(Metric)
    for metric, definition in METRIC_DEFINITIONS.items():
        sql_context = METRIC_SEMANTIC_CONTEXTS[metric]
        assert sql_context.chinese_name == definition.display_name
        assert sql_context.business_definition == definition.business_definition


@pytest.mark.parametrize(
    ("metric", "chinese_name", "expected_rules", "expected_result_columns"),
    [
        (
            Metric.CURRENT_STAGE_DISTRIBUTION,
            "当前阶段分布",
            ("current_stage 当前快照", "完整四阶段域", "lead_count = 0"),
            {"stage", "lead_count"},
        ),
        (
            Metric.PROFESSIONAL_FOLLOW_UP_SUMMARY,
            "专业复核数量与比例",
            ("need_professional_follow_up IS TRUE", "nullif(total_count, 0)"),
            {"total_count", "review_count", "review_rate"},
        ),
        (
            Metric.WECHAT_ADDED_CONVERSION_RATE,
            "加企微转化率",
            ("stage = 'wechat_added'", "occurred_at < observation_end_at"),
            {"total_count", "converted_count", "conversion_rate"},
        ),
        (
            Metric.DEEP_CONSULTATION_CONVERSION_RATE,
            "深度咨询转化率",
            ("stage = 'deep_consultation'", "occurred_at < observation_end_at"),
            {"total_count", "converted_count", "conversion_rate"},
        ),
        (
            Metric.FIRST_STAGE_REACH_DURATION,
            "首次阶段推进用时",
            (
                "min(occurred_at)",
                "percentile_cont(0.5)",
                "排除 NULL 维度和 NULL median_duration",
            ),
            {"total_count", "valid_sample_count", "median_duration"},
        ),
    ],
)
def test_remaining_metric_contexts_preserve_confirmed_semantics(
    metric: Metric,
    chinese_name: str,
    expected_rules: tuple[str, ...],
    expected_result_columns: set[str],
) -> None:
    metric_context = json.loads(build_metric_semantic_context(metric))
    rendered_rules = " ".join(metric_context["calculation_rules"])

    assert metric_context["chinese_name"] == chinese_name
    assert all(rule in rendered_rules for rule in expected_rules)
    assert set(metric_context["result_columns"]) == expected_result_columns


def test_safe_schema_context_exposes_only_three_safe_views() -> None:
    safe_schema_context = build_safe_schema_context()

    exposed_safe_objects = set(
        re.findall(r"analytics_safe\.[a-z_]+", safe_schema_context)
    )
    assert exposed_safe_objects == {
        "analytics_safe.published_contents",
        "analytics_safe.leads",
        "analytics_safe.lead_stage_events",
    }
    assert "analytics.published_contents" not in safe_schema_context
    assert "analytics.leads" not in safe_schema_context
    assert "analytics.lead_stage_events" not in safe_schema_context
    assert "source_platform: varchar(50)，可空" in safe_schema_context
    assert "source_content_id: varchar(64)，可空" in safe_schema_context
    assert "wechat_added：已添加企微" in safe_schema_context


def test_dimension_context_contains_confirmed_grouping_and_ranking_rules() -> None:
    dimension_context = build_dimension_semantic_context()

    assert "source_platform：来源平台" in dimension_context
    assert "source_content：来源内容" in dimension_context
    assert "普通分组保留维度值为 NULL" in dimension_context
    assert "TopN 排名必须排除分组维度为 NULL" in dimension_context
    assert "使用 LEFT JOIN" in dimension_context
    assert "必须显式使用 NULLS LAST" in dimension_context
    assert "LIMIT 使用 ranking.limit" in dimension_context


def test_system_prompt_fixes_sql_generation_boundary() -> None:
    system_prompt = build_sql_generation_system_prompt()

    assert "PostgreSQL" in system_prompt
    assert "只允许 SELECT" in system_prompt
    assert "只能访问 safe_schema" in system_prompt
    assert "不得使用 SELECT *" in system_prompt
    assert "只输出原始 SQL 文本" in system_prompt
    assert "不得修改 QueryIntent" in system_prompt
    assert "不表示候选 SQL 已通过安全校验" in system_prompt


def test_user_prompt_contains_four_ordered_context_sections() -> None:
    intent = build_new_lead_count_intent()

    user_prompt = build_sql_generation_user_prompt(intent)

    section_tags = [
        "<metric_semantics>",
        "<dimension_semantics>",
        "<safe_schema>",
        "<query_intent>",
    ]
    section_positions = [user_prompt.index(tag) for tag in section_tags]
    assert section_positions == sorted(section_positions)
    assert '"metric": "new_lead_count"' in user_prompt
    assert '"source_platform": "xiaohongshu"' in user_prompt
    assert '"group_by": "source_content"' in user_prompt
    assert '"direction": "desc"' in user_prompt
    assert '"limit": 3' in user_prompt
    assert '"observation_end_at": null' in user_prompt


def test_messages_reuse_system_and_user_prompt_builders() -> None:
    intent = build_new_lead_count_intent()

    messages = build_sql_generation_messages(intent)

    assert messages == [
        {
            "role": "system",
            "content": build_sql_generation_system_prompt(),
        },
        {
            "role": "user",
            "content": build_sql_generation_user_prompt(intent),
        },
    ]


def test_generate_sql_candidate_preserves_raw_output_and_call_contract(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    intent = build_new_lead_count_intent()
    raw_sql = " \nSELECT count(DISTINCT lead_id) AS new_lead_count\nFROM analytics_safe.leads;\n"
    client = Mock()
    client.chat.completions.create.return_value = SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(content=raw_sql),
            )
        ],
        model="deepseek-chat-actual",
    )
    observer = Mock(side_effect=lambda **kwargs: kwargs["call"]())
    monkeypatch.setattr(
        analytics_sql_generation_service,
        "execute_observed_chat_completion",
        observer,
    )

    candidate = generate_sql_candidate(
        intent=intent,
        client=client,
        model_name="deepseek-chat-requested",
    )

    assert candidate.raw_sql == raw_sql
    assert candidate.model_name == "deepseek-chat-actual"
    assert observer.call_args.kwargs["stage"] is ModelCallStage.SQL_GENERATION
    assert observer.call_args.kwargs["requested_model"] == (
        "deepseek-chat-requested"
    )
    client.chat.completions.create.assert_called_once_with(
        model="deepseek-chat-requested",
        messages=build_sql_generation_messages(intent),
        stream=False,
        temperature=0.0,
    )


@pytest.mark.parametrize("empty_content", [None, "", " \n\t"])
def test_generate_sql_candidate_rejects_missing_or_blank_output(
    empty_content: str | None,
) -> None:
    client = Mock()
    client.chat.completions.create.return_value = SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(content=empty_content),
            )
        ],
        model="deepseek-chat-actual",
    )

    with pytest.raises(RuntimeError, match="模型没有返回 SQL 候选内容"):
        generate_sql_candidate(
            intent=build_new_lead_count_intent(),
            client=client,
            model_name="deepseek-chat-requested",
        )
