from sqlalchemy import text
from sqlalchemy.schema import CreateSchema

from app.core.database import Base, engine
from app.models import (
    KnowledgeChunk,
    Lead,
    LeadRecord,
    LeadStageEvent,
    PublishedContent,
)


ANALYTICS_SCHEMA = "analytics"


def init_db():
    """创建分析 Schema 以及所有已注册的数据库表。"""
    with engine.begin() as connection:
        connection.execute(
            text("CREATE EXTENSION IF NOT EXISTS vector")
        )
        connection.execute(CreateSchema(ANALYTICS_SCHEMA, if_not_exists=True))
        Base.metadata.create_all(bind=connection)


if __name__ == "__main__":
    init_db()
    print(f"ensured table exists: {KnowledgeChunk.__tablename__}")
    print(f"ensured table exists: {PublishedContent.__tablename__}")
    print(f"ensured table exists: {Lead.__tablename__}")
    print(f"ensured table exists: {LeadStageEvent.__tablename__}")
    print(f"ensured table exists: {LeadRecord.__tablename__}")
