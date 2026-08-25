from enum import Enum
from typing import Annotated

from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from app.api.dependencies import get_app_runtime
from app.core.runtime import AppRuntime


PRIMARY_DATABASE_PROBE_SQL = "SELECT 1 FROM public.lead_records LIMIT 0"
ANALYTICS_SAFE_VIEWS = (
    "analytics_safe.leads",
    "analytics_safe.lead_stage_events",
    "analytics_safe.published_contents",
)

router = APIRouter(tags=["健康检查"])


class LivenessStatus(str, Enum):
    """公共存活状态：进程仍能处理最基本 HTTP 请求。"""

    ALIVE = "alive"


class ReadinessStatus(str, Enum):
    """公共就绪状态：检查对象已就绪或未就绪。"""

    READY = "ready"
    NOT_READY = "not_ready"


class LivenessResponse(BaseModel):
    status: LivenessStatus


class ReadinessComponents(BaseModel):
    primary_database: ReadinessStatus
    analytics_reader: ReadinessStatus


class ReadinessResponse(BaseModel):
    status: ReadinessStatus
    components: ReadinessComponents


def check_primary_database(engine: Engine) -> bool:
    """检查主数据库连接和 lead_records 对象访问，不读取业务明细。"""
    try:
        with engine.connect() as connection:
            connection.exec_driver_sql(PRIMARY_DATABASE_PROBE_SQL)
    except SQLAlchemyError:
        return False
    return True


def check_analytics_reader(engine: Engine) -> bool:
    """检查固定 reader 身份、只读事务和三个安全分析视图。"""
    try:
        with engine.connect() as connection:
            with connection.begin():
                connection.exec_driver_sql("SET TRANSACTION READ ONLY")
                current_user, transaction_read_only = connection.exec_driver_sql(
                    "SELECT current_user, "
                    "current_setting('transaction_read_only')"
                ).one()
                if (
                    current_user != "yitai_analytics_reader"
                    or transaction_read_only != "on"
                ):
                    return False
                for view_name in ANALYTICS_SAFE_VIEWS:
                    connection.exec_driver_sql(
                        f"SELECT 1 FROM {view_name} LIMIT 0"
                    )
    except SQLAlchemyError:
        return False
    return True


def _component_status(is_ready: bool) -> ReadinessStatus:
    return ReadinessStatus.READY if is_ready else ReadinessStatus.NOT_READY


@router.get("/health", response_model=LivenessResponse)
@router.get("/health/live", response_model=LivenessResponse)
def get_liveness() -> LivenessResponse:
    """只回答进程是否仍能处理最基本的 HTTP 请求。"""
    return LivenessResponse(status=LivenessStatus.ALIVE)


@router.get(
    "/health/ready",
    response_model=ReadinessResponse,
    responses={
        status.HTTP_503_SERVICE_UNAVAILABLE: {
            "model": ReadinessResponse,
            "description": "应用进程存活，但主演示所需数据库条件尚未就绪",
        },
    },
)
def get_readiness(
    response: Response,
    runtime: Annotated[AppRuntime, Depends(get_app_runtime)],
) -> ReadinessResponse:
    """按已确认合同检查主演示所需的本地数据库条件。"""
    primary_status = _component_status(
        check_primary_database(runtime.primary_engine)
    )
    reader_status = _component_status(
        check_analytics_reader(runtime.analytics_reader_engine)
    )
    overall_status = (
        ReadinessStatus.READY
        if primary_status is ReadinessStatus.READY
        and reader_status is ReadinessStatus.READY
        else ReadinessStatus.NOT_READY
    )
    if overall_status is ReadinessStatus.NOT_READY:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return ReadinessResponse(
        status=overall_status,
        components=ReadinessComponents(
            primary_database=primary_status,
            analytics_reader=reader_status,
        ),
    )
