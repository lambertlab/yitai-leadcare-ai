"""提供仅供智能问数执行查询使用的独立只读数据库会话工厂。"""

import os

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

ANALYTICS_READER_DATABASE_URL = os.getenv(
    "ANALYTICS_READER_DATABASE_URL",
)

if not ANALYTICS_READER_DATABASE_URL:
    raise RuntimeError("缺失环境变量 ANALYTICS_READER_DATABASE_URL")

analytics_reader_engine = create_engine(ANALYTICS_READER_DATABASE_URL)
AnalyticsReaderSessionLocal = sessionmaker(
    bind=analytics_reader_engine,
    autoflush=False,
    autocommit=False,
)
