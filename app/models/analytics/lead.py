from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database_base import Base


class Lead(Base):
    """记录可用于安全运营分析的线索当前快照。"""

    __tablename__ = "leads"
    __table_args__ = (
        CheckConstraint("source_platform IN ('xiaohongshu', 'douyin')"),
        CheckConstraint(
            "current_stage IN "
            "('level_one', 'wechat_guided', 'wechat_added', 'deep_consultation')"
        ),
        {"schema": "analytics"},
    )

    lead_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    established_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    source_platform: Mapped[str | None] = mapped_column(String(50), nullable=True)
    source_content_id: Mapped[str | None] = mapped_column(
        String(64),
        ForeignKey("analytics.published_contents.content_id"),
        nullable=True,
    )
    current_stage: Mapped[str] = mapped_column(String(50), nullable=False)
    need_professional_follow_up: Mapped[bool] = mapped_column(Boolean, nullable=False)
