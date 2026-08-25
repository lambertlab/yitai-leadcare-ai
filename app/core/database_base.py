from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """仅保存 ORM 元数据定义，不创建数据库运行资源。"""
