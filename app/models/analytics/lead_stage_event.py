from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database_base import Base


class LeadStageEvent(Base):
    """记录线索在业务时间进入指定阶段的历史事件。"""

    __tablename__ = "lead_stage_events"
    __table_args__ = (
        CheckConstraint(
            "stage IN "
            "('level_one', 'wechat_guided', 'wechat_added', 'deep_consultation')"
        ),
        {"schema": "analytics"},
    )

    event_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    lead_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("analytics.leads.lead_id"),
        nullable=False,
    )
    stage: Mapped[str] = mapped_column(String(50), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
