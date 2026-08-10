from sqlalchemy import CheckConstraint

from app.core.database import Base
from app.models import Lead, LeadStageEvent, PublishedContent


def _check_constraint_sql(model) -> set[str]:
    """返回模型表中所有检查约束的 SQL 表达式。"""
    return {
        str(constraint.sqltext)
        for constraint in model.__table__.constraints
        if isinstance(constraint, CheckConstraint)
    }


def test_analytics_models_are_registered_in_expected_schema() -> None:
    """三个分析模型应注册在 analytics Schema 中。"""
    assert PublishedContent.__table__.schema == "analytics"
    assert Lead.__table__.schema == "analytics"
    assert LeadStageEvent.__table__.schema == "analytics"
    assert {
        "analytics.published_contents",
        "analytics.leads",
        "analytics.lead_stage_events",
    }.issubset(Base.metadata.tables)


def test_published_content_has_minimum_analysis_columns() -> None:
    """内容表只保留来源归因所需的最小字段和平台约束。"""
    table = PublishedContent.__table__

    assert set(table.columns.keys()) == {
        "content_id",
        "content_name",
        "platform",
        "published_at",
    }
    assert {column.name for column in table.primary_key.columns} == {"content_id"}
    assert table.c.published_at.type.timezone is True
    assert _check_constraint_sql(PublishedContent) == {
        "platform IN ('xiaohongshu', 'douyin')"
    }


def test_lead_has_minimum_analysis_columns_and_content_reference() -> None:
    """线索表应表达当前快照、可空来源以及内容归因关系。"""
    table = Lead.__table__

    assert set(table.columns.keys()) == {
        "lead_id",
        "established_at",
        "source_platform",
        "source_content_id",
        "current_stage",
        "need_professional_follow_up",
    }
    assert {column.name for column in table.primary_key.columns} == {"lead_id"}
    assert table.c.source_platform.nullable is True
    assert table.c.source_content_id.nullable is True
    assert table.c.established_at.type.timezone is True
    assert table.c.current_stage.type.length == 50
    assert {foreign_key.target_fullname for foreign_key in table.foreign_keys} == {
        "analytics.published_contents.content_id"
    }
    assert _check_constraint_sql(Lead) == {
        "source_platform IN ('xiaohongshu', 'douyin')",
        "current_stage IN "
        "('level_one', 'wechat_guided', 'wechat_added', 'deep_consultation')",
    }


def test_stage_event_has_minimum_analysis_columns_and_lead_reference() -> None:
    """阶段事件表应表达稳定事件身份、所属线索、阶段和发生时间。"""
    table = LeadStageEvent.__table__

    assert set(table.columns.keys()) == {
        "event_id",
        "lead_id",
        "stage",
        "occurred_at",
    }
    assert {column.name for column in table.primary_key.columns} == {"event_id"}
    assert table.c.occurred_at.type.timezone is True
    assert table.c.stage.type.length == 50
    assert {foreign_key.target_fullname for foreign_key in table.foreign_keys} == {
        "analytics.leads.lead_id"
    }
    assert _check_constraint_sql(LeadStageEvent) == {
        "stage IN "
        "('level_one', 'wechat_guided', 'wechat_added', 'deep_consultation')"
    }
