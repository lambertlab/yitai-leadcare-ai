from datetime import datetime

from sqlalchemy import func, select

from app.core.database import SessionLocal
from app.models.analytics import Lead


JULY_START_AT = datetime.fromisoformat("2026-07-01T00:00:00+08:00")
JULY_END_AT = datetime.fromisoformat("2026-08-01T00:00:00+08:00")


def test_get_lead_by_primary_key() -> None:
    """主键查询应区分已存在线索和不存在的线索。"""
    with SessionLocal() as session:
        lead = session.get(Lead, "lead_001")
        assert lead is not None
        assert lead.lead_id == "lead_001"
        not_exists_lead = session.get(Lead, "not_exists_lead_001")
        assert not_exists_lead is None


def test_scalar_returns_lead_count() -> None:
    """单个聚合值应通过 scalar 读取。"""
    with SessionLocal() as session:
        stmt = select(func.count()).select_from(Lead)
        assert session.scalar(stmt) == 8


def test_scalars_returns_july_lead_ids() -> None:
    """单列多行查询应返回按建档时间稳定排序的 7 月线索 ID。"""
    with SessionLocal() as session:
        statement = (
            select(Lead.lead_id)
            .where(Lead.established_at >= JULY_START_AT)
            .where(Lead.established_at < JULY_END_AT)
            .order_by(Lead.established_at, Lead.lead_id)
        )
        assert session.scalars(statement).all() == [
            "lead_001",
            "lead_002",
            "lead_008",
            "lead_003",
            "lead_007",
            "lead_004",
        ]


def test_execute_returns_lead_stage_rows() -> None:
    """多列查询应保留可通过列名读取的 Row 结构。"""
    with SessionLocal() as session:
        statement = select(Lead.lead_id, Lead.current_stage).order_by(Lead.lead_id)
        lead_stage_list = session.execute(statement).all()
        assert len(lead_stage_list) == 8
        assert lead_stage_list[0].lead_id == "lead_001"
        assert lead_stage_list[0].current_stage == "deep_consultation"
