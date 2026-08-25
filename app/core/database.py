import os

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.database_base import Base


DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+psycopg://yitai:yitai_dev@localhost:5432/yitai_leadcare",
)

engine = create_engine(DATABASE_URL)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
