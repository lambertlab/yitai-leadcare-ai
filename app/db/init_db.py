from app.core.database import Base, engine
from app.models import LeadRecord


def init_db():
    Base.metadata.create_all(bind=engine)


if __name__ == "__main__":
    init_db()
    print(f"created table: {LeadRecord.__tablename__}")
