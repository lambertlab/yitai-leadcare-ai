from collections import defaultdict

from sqlalchemy import func, select

from app.core.database import SessionLocal
from app.db.seed_analytics import (
    ANALYTICS_OBSERVATION_CUTOFF,
    build_synthetic_contents,
    build_synthetic_leads,
    build_synthetic_stage_events,
    seed_analytics_data,
)
from app.models import Lead, LeadStageEvent, PublishedContent


def test_synthetic_analytics_fixture_has_fixed_unique_ids() -> None:
    """标准合成数据应保持固定数量和唯一身份。"""
    contents = build_synthetic_contents()
    leads = build_synthetic_leads()
    events = build_synthetic_stage_events()

    assert len(contents) == 3
    assert len(leads) == 8
    assert len(events) == 21
    assert len({content.content_id for content in contents}) == len(contents)
    assert len({lead.lead_id for lead in leads}) == len(leads)
    assert len({event.event_id for event in events}) == len(events)
    assert ANALYTICS_OBSERVATION_CUTOFF.isoformat() == "2026-09-01T00:00:00+08:00"


def test_synthetic_leads_have_consistent_sources_and_event_history() -> None:
    """标准线索的内容归因、初始事件和当前快照应保持一致。"""
    contents = {
        content.content_id: content for content in build_synthetic_contents()
    }
    leads = {lead.lead_id: lead for lead in build_synthetic_leads()}
    events_by_lead = defaultdict(list)
    for event in build_synthetic_stage_events():
        events_by_lead[event.lead_id].append(event)

    assert set(events_by_lead) == set(leads)
    for lead in leads.values():
        if lead.source_content_id is not None:
            assert lead.source_content_id in contents
            assert lead.source_platform == contents[lead.source_content_id].platform

        events = events_by_lead[lead.lead_id]
        assert any(
            event.stage == "level_one"
            and event.occurred_at == lead.established_at
            for event in events
        )
        assert all(event.occurred_at >= lead.established_at for event in events)
        latest_event = max(events, key=lambda event: event.occurred_at)
        assert latest_event.stage == lead.current_stage


def test_synthetic_fixture_preserves_explicit_stage_and_reentry_cases() -> None:
    """标准事件应保留显式阶段事实和真实重入案例。"""
    events_by_lead = defaultdict(list)
    for event in build_synthetic_stage_events():
        events_by_lead[event.lead_id].append(event)

    lead_004_stages = {event.stage for event in events_by_lead["lead_004"]}
    assert "deep_consultation" in lead_004_stages
    assert "wechat_added" not in lead_004_stages

    lead_006_events = events_by_lead["lead_006"]
    assert sum(event.stage == "wechat_added" for event in lead_006_events) == 2
    assert any(event.stage == "level_one" for event in lead_006_events[1:])


def test_seed_analytics_data_is_idempotent() -> None:
    """重复初始化应保持固定对象数量，不产生重复数据。"""
    expected_summary = {"contents": 3, "leads": 8, "stage_events": 21}

    assert seed_analytics_data() == expected_summary
    assert seed_analytics_data() == expected_summary

    with SessionLocal() as session:
        assert session.scalar(select(func.count()).select_from(PublishedContent)) == 3
        assert session.scalar(select(func.count()).select_from(Lead)) == 8
        assert session.scalar(select(func.count()).select_from(LeadStageEvent)) == 21
