from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database_base import Base


class PublishedContent(Base):
    """表示可用于线索来源归因的已发布内容。"""

    __tablename__ = "published_contents"
    __table_args__ = (
        CheckConstraint("platform IN ('xiaohongshu', 'douyin')"),
        {"schema": "analytics"},
    )

    content_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    content_name: Mapped[str] = mapped_column(String(200), nullable=False)
    platform: Mapped[str] = mapped_column(String(50), nullable=False)
    published_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
