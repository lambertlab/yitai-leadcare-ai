from datetime import datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.database import SessionLocal
from app.models.analytics import Lead, LeadStageEvent, PublishedContent


DUPLICATE_KEY_SQLSTATE = "23505"
FOREIGN_KEY_SQLSTATE = "23503"
NOT_NULL_SQLSTATE = "23502"
CHECK_CONSTRAINT_SQLSTATE = "23514"
TEST_OCCURRED_AT = datetime.fromisoformat("2026-07-01T09:00:00+08:00")


def _assert_insert_rejected(record: object, expected_sqlstate: str) -> None:
    """验证数据库以预期约束类型拒绝写入，并清理失败事务。"""
    session = SessionLocal()

    try:
        session.add(record)
        with pytest.raises(IntegrityError) as error:
            session.flush()

        assert getattr(error.value.orig, "sqlstate", None) == expected_sqlstate
    finally:
        session.rollback()
        session.close()


@pytest.mark.parametrize(
    "record",
    (
        pytest.param(
            PublishedContent(
                content_id="content_001",
                content_name="重复内容主键测试",
                platform="xiaohongshu",
                published_at=TEST_OCCURRED_AT,
            ),
            id="published-content",
        ),
        pytest.param(
            Lead(
                lead_id="lead_001",
                established_at=TEST_OCCURRED_AT,
                source_platform=None,
                source_content_id=None,
                current_stage="level_one",
                need_professional_follow_up=False,
            ),
            id="lead",
        ),
        pytest.param(
            LeadStageEvent(
                event_id="event_001",
                lead_id="lead_001",
                stage="level_one",
                occurred_at=TEST_OCCURRED_AT,
            ),
            id="lead-stage-event",
        ),
    ),
)
def test_duplicate_business_ids_are_rejected(record: object) -> None:
    """三类稳定业务 ID 重复时都应由主键拒绝。"""
    _assert_insert_rejected(record, DUPLICATE_KEY_SQLSTATE)


def test_lead_with_unknown_source_content_is_rejected() -> None:
    """线索引用不存在的来源内容时应由外键拒绝。"""
    _assert_insert_rejected(
        Lead(
            lead_id="contract_orphan_content_lead",
            established_at=TEST_OCCURRED_AT,
            source_platform="xiaohongshu",
            source_content_id="missing_content_for_contract_test",
            current_stage="level_one",
            need_professional_follow_up=False,
        ),
        FOREIGN_KEY_SQLSTATE,
    )


def test_stage_event_with_unknown_lead_is_rejected() -> None:
    """阶段事件引用不存在线索时应由外键拒绝。"""
    _assert_insert_rejected(
        LeadStageEvent(
            event_id="contract_orphan_lead_event",  # 合法且唯一的 event_id
            lead_id="missing_lead_for_contract_test",  # 非空但不存在的 lead_id
            stage="level_one",  # 合法 stage
            occurred_at=datetime.fromisoformat(  # 固定的带时区时间
                "2026-07-01T00:00:00+08:00"
            ),
        ),
        FOREIGN_KEY_SQLSTATE,
    )


@pytest.mark.parametrize(
    "record",
    (
        pytest.param(
            PublishedContent(
                content_id="contract_invalid_content_platform",
                content_name="非法内容平台测试",
                platform="unknown_platform",
                published_at=TEST_OCCURRED_AT,
            ),
            id="published-content-platform",
        ),
        pytest.param(
            Lead(
                lead_id="contract_invalid_lead_platform",
                established_at=TEST_OCCURRED_AT,
                source_platform="unknown_platform",
                source_content_id=None,
                current_stage="level_one",
                need_professional_follow_up=False,
            ),
            id="lead-source-platform",
        ),
        pytest.param(
            Lead(
                lead_id="contract_invalid_current_stage",
                established_at=TEST_OCCURRED_AT,
                source_platform=None,
                source_content_id=None,
                current_stage="unknown_stage",
                need_professional_follow_up=False,
            ),
            id="lead-current-stage",
        ),
        pytest.param(
            LeadStageEvent(
                event_id="contract_invalid_event_stage",
                lead_id="lead_001",
                stage="unknown_stage",
                occurred_at=TEST_OCCURRED_AT,
            ),
            id="lead-stage-event-stage",
        ),
    ),
)
def test_values_outside_controlled_sets_are_rejected(record: object) -> None:
    """平台和阶段超出受控集合时应由检查约束拒绝。"""
    _assert_insert_rejected(record, CHECK_CONSTRAINT_SQLSTATE)


@pytest.mark.parametrize(
    "record",
    (
        pytest.param(
            PublishedContent(
                content_id="contract_null_content_name",
                content_name=None,
                platform="xiaohongshu",
                published_at=TEST_OCCURRED_AT,
            ),
            id="published-content",
        ),
        pytest.param(
            Lead(
                lead_id="contract_null_current_stage",
                established_at=TEST_OCCURRED_AT,
                source_platform=None,
                source_content_id=None,
                current_stage=None,
                need_professional_follow_up=False,
            ),
            id="lead",
        ),
        pytest.param(
            LeadStageEvent(
                event_id="contract_null_occurred_at",
                lead_id="lead_001",
                stage="level_one",
                occurred_at=None,
            ),
            id="lead-stage-event",
        ),
    ),
)
def test_representative_required_fields_reject_null(record: object) -> None:
    """每张表的代表性必填业务字段为 NULL 时应被拒绝。"""
    _assert_insert_rejected(record, NOT_NULL_SQLSTATE)


def test_stage_event_before_establishment_is_allowed_but_rolled_back() -> None:
    """阶段事件早于线索建档时数据库允许写入，但测试应识别并回滚。"""
    event_id = "semantic_event_before_establishment"
    write_session = SessionLocal()

    try:
        event = LeadStageEvent(
            event_id=event_id,
            lead_id="lead_001",
            stage="level_one",
            occurred_at=TEST_OCCURRED_AT - timedelta(hours=1),
        )
        write_session.add(event)
        write_session.flush()

        assert write_session.get(LeadStageEvent, event_id) is not None
    finally:
        write_session.rollback()
        write_session.close()

    verify_session = SessionLocal()

    try:
        assert verify_session.get(LeadStageEvent, event_id) is None
    finally:
        verify_session.close()


def test_current_stage_conflict_with_latest_event_is_allowed_but_rolled_back() -> None:
    """当前阶段与最新事件冲突时数据库允许写入，但测试应识别并回滚。"""
    lead_id = "semantic_current_stage_conflict_lead"
    level_one_event_id = "semantic_current_stage_initial_event"
    deep_consultation_event_id = "semantic_current_stage_latest_event"
    established_at = TEST_OCCURRED_AT
    level_one_occurred_at = established_at
    deep_consultation_occurred_at = level_one_occurred_at + timedelta(days=1)

    session = SessionLocal()
    try:
        lead = Lead(
            lead_id=lead_id,
            established_at=established_at,
            source_platform="xiaohongshu",
            source_content_id="content_001",
            current_stage="wechat_added",
            need_professional_follow_up=False,
        )
        session.add(lead)
        session.add(
            LeadStageEvent(
                event_id=level_one_event_id,
                lead_id=lead_id,
                stage="level_one",
                occurred_at=level_one_occurred_at,
            )
        )
        session.add(
            LeadStageEvent(
                event_id=deep_consultation_event_id,
                lead_id=lead_id,
                stage="deep_consultation",
                occurred_at=deep_consultation_occurred_at,
            )
        )

        session.flush()

        latest_event = session.scalar(
            select(LeadStageEvent)
            .where(LeadStageEvent.lead_id == lead_id)
            .order_by(LeadStageEvent.occurred_at.desc())
            .limit(1)
        )

        assert latest_event is not None
        assert lead.current_stage != latest_event.stage
    finally:
        session.rollback()
        session.close()

    with SessionLocal() as check_session:
        assert check_session.get(Lead, lead_id) is None
        assert check_session.get(LeadStageEvent, level_one_event_id) is None
        assert check_session.get(LeadStageEvent, deep_consultation_event_id) is None


def test_source_platform_conflict_with_content_is_allowed_but_rolled_back() -> None:
    """来源平台与内容平台冲突可写入，但应被识别并在测试后回滚。"""
    session = SessionLocal()
    established_at = TEST_OCCURRED_AT
    occurred_at = established_at
    lead_id = "semantic_platform_conflict_lead"
    event_id = "semantic_platform_conflict_event"

    try:
        lead = Lead(
            lead_id=lead_id,
            established_at=established_at,
            source_platform="douyin",
            source_content_id="content_001",
            current_stage="level_one",
            need_professional_follow_up=False,
        )
        session.add(lead)
        session.add(
            LeadStageEvent(
                event_id=event_id,
                lead_id=lead_id,
                stage="level_one",
                occurred_at=occurred_at,
            )
        )
        session.flush()

        source_content = session.get(PublishedContent, lead.source_content_id)

        assert source_content is not None
        assert lead.source_platform != source_content.platform
    finally:
        session.rollback()
        session.close()

    with SessionLocal() as check_session:
        assert check_session.get(Lead, lead_id) is None
        assert check_session.get(LeadStageEvent, event_id) is None


def test_missing_initial_stage_event_is_allowed_but_rolled_back() -> None:
    """缺少建档初始事件时数据库允许写入，但测试应识别并回滚。"""
    session = SessionLocal()
    lead_id = "semantic_missing_initial_stage_lead"
    event_id = "semantic_missing_initial_stage_event"
    established_at = TEST_OCCURRED_AT
    occurred_at = established_at + timedelta(days=1)

    try:
        lead = Lead(
            lead_id=lead_id,
            established_at=established_at,
            source_platform="xiaohongshu",
            source_content_id="content_001",
            current_stage="wechat_added",
            need_professional_follow_up=False,
        )
        session.add(lead)
        session.add(
            LeadStageEvent(
                event_id=event_id,
                lead_id=lead_id,
                stage="wechat_added",
                occurred_at=occurred_at,
            )
        )

        session.flush()

        assert session.scalar(
            select(LeadStageEvent)
            .where(LeadStageEvent.lead_id == lead_id)
            .where(LeadStageEvent.stage == "level_one")
            .where(LeadStageEvent.occurred_at == established_at)
            .limit(1)
        ) is None

        latest_event = session.scalar(
            select(LeadStageEvent)
            .where(LeadStageEvent.lead_id == lead_id)
            .order_by(LeadStageEvent.occurred_at.desc())
            .limit(1)
        )
        assert latest_event is not None
        assert latest_event.stage == lead.current_stage
    finally:
        session.rollback()
        session.close()

    with SessionLocal() as check_session:
        assert check_session.get(Lead, lead_id) is None
        assert check_session.get(LeadStageEvent, event_id) is None


def test_same_stage_facts_with_different_event_ids_are_allowed_but_rolled_back() -> None:
    """身份不同但其余事实相同的事件可写入，但应暴露并在测试后回滚。"""
    session = SessionLocal()
    lead_id = "semantic_same_stage_fact_lead"
    event_id = "semantic_same_stage_initial_event"
    first_event_id = "semantic_same_stage_first_event"
    second_event_id = "semantic_same_stage_second_event"
    established_at = TEST_OCCURRED_AT
    level_one_occurred_at = established_at
    wechat_added_at = established_at + timedelta(days=1)

    try:
        session.add_all(
            [
                Lead(
                    lead_id=lead_id,
                    established_at=established_at,
                    source_platform="xiaohongshu",
                    source_content_id="content_001",
                    current_stage="wechat_added",
                    need_professional_follow_up=False,
                ),
                LeadStageEvent(
                    event_id=event_id,
                    lead_id=lead_id,
                    stage="level_one",
                    occurred_at=level_one_occurred_at,
                ),
                LeadStageEvent(
                    event_id=first_event_id,
                    lead_id=lead_id,
                    stage="wechat_added",
                    occurred_at=wechat_added_at,
                ),
                LeadStageEvent(
                    event_id=second_event_id,
                    lead_id=lead_id,
                    stage="wechat_added",
                    occurred_at=wechat_added_at,
                ),
            ]
        )
        session.flush()

        same_fact_event_ids = session.scalars(
            select(LeadStageEvent.event_id)
            .where(LeadStageEvent.lead_id == lead_id)
            .where(LeadStageEvent.stage == "wechat_added")
            .where(LeadStageEvent.occurred_at == wechat_added_at)
            .order_by(LeadStageEvent.event_id)
        ).all()
        assert same_fact_event_ids == [first_event_id, second_event_id]
    finally:
        session.rollback()
        session.close()

    with SessionLocal() as check_session:
        assert check_session.get(Lead, lead_id) is None
        assert check_session.get(LeadStageEvent, event_id) is None
        assert check_session.get(LeadStageEvent, first_event_id) is None
        assert check_session.get(LeadStageEvent, second_event_id) is None
