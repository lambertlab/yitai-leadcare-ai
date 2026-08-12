"""初始化用于智能问数学习与评测的固定合成分析数据。"""

from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.db.init_db import init_db
from app.models import Lead, LeadStageEvent, PublishedContent


BUSINESS_TIMEZONE = ZoneInfo("Asia/Shanghai")


def _business_time(
    month: int,
    day: int,
    hour: int,
    minute: int = 0,
    second: int = 0,
) -> datetime:
    """构造 2026 年 Asia/Shanghai 时区的固定业务时间。"""
    return datetime(
        2026,
        month,
        day,
        hour,
        minute,
        second,
        tzinfo=BUSINESS_TIMEZONE,
    )


ANALYTICS_OBSERVATION_CUTOFF = _business_time(9, 1, 0)


def build_synthetic_contents() -> tuple[PublishedContent, ...]:
    """构造固定的合成发布内容。"""
    return (
        PublishedContent(
            content_id="content_001",
            content_name="日常健康管理经验分享",
            platform="xiaohongshu",
            published_at=_business_time(6, 20, 9),
        ),
        PublishedContent(
            content_id="content_002",
            content_name="日常健康管理经验分享",
            platform="douyin",
            published_at=_business_time(6, 25, 9),
        ),
        PublishedContent(
            content_id="content_003",
            content_name="生活方式管理经验分享",
            platform="xiaohongshu",
            published_at=_business_time(7, 15, 12),
        ),
    )


def build_synthetic_leads() -> tuple[Lead, ...]:
    """构造固定的合成线索当前快照。"""
    return (
        Lead(
            lead_id="lead_001",
            established_at=_business_time(7, 1, 9),
            source_platform="xiaohongshu",
            source_content_id="content_001",
            current_stage="deep_consultation",
            need_professional_follow_up=True,
        ),
        Lead(
            lead_id="lead_002",
            established_at=_business_time(7, 10, 10),
            source_platform="douyin",
            source_content_id="content_002",
            current_stage="wechat_added",
            need_professional_follow_up=False,
        ),
        Lead(
            lead_id="lead_003",
            established_at=_business_time(7, 20, 12),
            source_platform="xiaohongshu",
            source_content_id="content_003",
            current_stage="level_one",
            need_professional_follow_up=False,
        ),
        Lead(
            lead_id="lead_004",
            established_at=_business_time(7, 31, 23, 59, 59),
            source_platform="xiaohongshu",
            source_content_id=None,
            current_stage="deep_consultation",
            need_professional_follow_up=True,
        ),
        Lead(
            lead_id="lead_005",
            established_at=_business_time(8, 1, 0),
            source_platform=None,
            source_content_id=None,
            current_stage="wechat_added",
            need_professional_follow_up=False,
        ),
        Lead(
            lead_id="lead_006",
            established_at=_business_time(8, 5, 9),
            source_platform="douyin",
            source_content_id=None,
            current_stage="wechat_added",
            need_professional_follow_up=True,
        ),
        Lead(
            lead_id="lead_007",
            established_at=_business_time(7, 25, 8),
            source_platform="xiaohongshu",
            source_content_id="content_001",
            current_stage="wechat_added",
            need_professional_follow_up=False,
        ),
        Lead(
            lead_id="lead_008",
            established_at=_business_time(7, 15, 15),
            source_platform="douyin",
            source_content_id=None,
            current_stage="level_one",
            need_professional_follow_up=False,
        ),
    )


def build_synthetic_stage_events() -> tuple[LeadStageEvent, ...]:
    """构造固定的合成线索阶段事件。"""
    return (
        LeadStageEvent(
            event_id="event_001",
            lead_id="lead_001",
            stage="level_one",
            occurred_at=_business_time(7, 1, 9),
        ),
        LeadStageEvent(
            event_id="event_002",
            lead_id="lead_001",
            stage="wechat_added",
            occurred_at=_business_time(7, 2, 9),
        ),
        LeadStageEvent(
            event_id="event_003",
            lead_id="lead_001",
            stage="deep_consultation",
            occurred_at=_business_time(7, 5, 9),
        ),
        LeadStageEvent(
            event_id="event_004",
            lead_id="lead_002",
            stage="level_one",
            occurred_at=_business_time(7, 10, 10),
        ),
        LeadStageEvent(
            event_id="event_005",
            lead_id="lead_002",
            stage="wechat_guided",
            occurred_at=_business_time(7, 10, 12),
        ),
        LeadStageEvent(
            event_id="event_006",
            lead_id="lead_002",
            stage="wechat_added",
            occurred_at=_business_time(8, 2, 10),
        ),
        LeadStageEvent(
            event_id="event_007",
            lead_id="lead_003",
            stage="level_one",
            occurred_at=_business_time(7, 20, 12),
        ),
        LeadStageEvent(
            event_id="event_008",
            lead_id="lead_004",
            stage="level_one",
            occurred_at=_business_time(7, 31, 23, 59, 59),
        ),
        LeadStageEvent(
            event_id="event_009",
            lead_id="lead_004",
            stage="deep_consultation",
            occurred_at=_business_time(8, 3, 23, 59, 59),
        ),
        LeadStageEvent(
            event_id="event_010",
            lead_id="lead_005",
            stage="level_one",
            occurred_at=_business_time(8, 1, 0),
        ),
        LeadStageEvent(
            event_id="event_011",
            lead_id="lead_005",
            stage="wechat_guided",
            occurred_at=_business_time(8, 1, 12),
        ),
        LeadStageEvent(
            event_id="event_012",
            lead_id="lead_005",
            stage="wechat_added",
            occurred_at=_business_time(8, 2, 0),
        ),
        LeadStageEvent(
            event_id="event_013",
            lead_id="lead_006",
            stage="level_one",
            occurred_at=_business_time(8, 5, 9),
        ),
        LeadStageEvent(
            event_id="event_014",
            lead_id="lead_006",
            stage="wechat_guided",
            occurred_at=_business_time(8, 5, 10),
        ),
        LeadStageEvent(
            event_id="event_015",
            lead_id="lead_006",
            stage="wechat_added",
            occurred_at=_business_time(8, 6, 9),
        ),
        LeadStageEvent(
            event_id="event_016",
            lead_id="lead_006",
            stage="level_one",
            occurred_at=_business_time(8, 7, 9),
        ),
        LeadStageEvent(
            event_id="event_017",
            lead_id="lead_006",
            stage="wechat_added",
            occurred_at=_business_time(8, 10, 9),
        ),
        LeadStageEvent(
            event_id="event_018",
            lead_id="lead_007",
            stage="level_one",
            occurred_at=_business_time(7, 25, 8),
        ),
        LeadStageEvent(
            event_id="event_019",
            lead_id="lead_007",
            stage="wechat_guided",
            occurred_at=_business_time(7, 25, 10),
        ),
        LeadStageEvent(
            event_id="event_020",
            lead_id="lead_007",
            stage="wechat_added",
            occurred_at=_business_time(7, 27, 8),
        ),
        LeadStageEvent(
            event_id="event_021",
            lead_id="lead_008",
            stage="level_one",
            occurred_at=_business_time(7, 15, 15),
        ),
    )


def _ensure_only_expected_ids(
    session: Session,
    id_column,
    expected_ids: set[str],
    table_name: str,
) -> None:
    """发现标准数据之外的行时停止初始化，避免覆盖未知数据。"""
    existing_ids = set(session.scalars(select(id_column)).all())
    unexpected_ids = existing_ids - expected_ids
    if unexpected_ids:
        unexpected = ", ".join(sorted(unexpected_ids))
        raise RuntimeError(f"{table_name} 存在非标准合成数据 ID：{unexpected}")


def seed_analytics_data() -> dict[str, int]:
    """幂等写入固定合成分析数据，并返回各对象数量。"""
    init_db()
    contents = build_synthetic_contents()
    leads = build_synthetic_leads()
    events = build_synthetic_stage_events()

    with SessionLocal.begin() as session:
        _ensure_only_expected_ids(
            session,
            PublishedContent.content_id,
            {content.content_id for content in contents},
            "analytics.published_contents",
        )
        _ensure_only_expected_ids(
            session,
            Lead.lead_id,
            {lead.lead_id for lead in leads},
            "analytics.leads",
        )
        _ensure_only_expected_ids(
            session,
            LeadStageEvent.event_id,
            {event.event_id for event in events},
            "analytics.lead_stage_events",
        )

        for content in contents:
            session.merge(content)
        session.flush()

        for lead in leads:
            session.merge(lead)
        session.flush()

        for event in events:
            session.merge(event)

    return {
        "contents": len(contents),
        "leads": len(leads),
        "stage_events": len(events),
    }


if __name__ == "__main__":
    summary = seed_analytics_data()
    print(f"seeded fixed synthetic analytics data: {summary}")
