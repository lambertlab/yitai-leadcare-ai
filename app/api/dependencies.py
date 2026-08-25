from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.core.runtime import AppRuntime


def get_app_runtime(request: Request) -> AppRuntime:
    """取得由 FastAPI lifespan 创建并持有的进程级运行资源。"""
    return request.app.state.runtime


def get_primary_database_session(
    runtime: Annotated[AppRuntime, Depends(get_app_runtime)],
) -> Iterator[Session]:
    """为一次正式 API 请求创建并关闭独立主数据库 Session。"""
    session = runtime.primary_session_factory()
    try:
        yield session
    finally:
        session.close()
