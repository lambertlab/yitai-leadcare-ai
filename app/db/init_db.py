from app.core.database import Base, engine
from app.models import KnowledgeChunk, LeadRecord


def init_db():
    Base.metadata.create_all(bind=engine)


if __name__ == "__main__":
    init_db()
    print(f"ensured table exists: {KnowledgeChunk.__tablename__}")
    print(f"ensured table exists: {LeadRecord.__tablename__}")
