"""提供智能问数公共 HTTP 路由及其生产运行依赖。"""

from dataclasses import dataclass
from datetime import datetime
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Response, status
from openai import OpenAI

from app.api.dependencies import get_app_runtime
from app.core.runtime import AppRuntime
from app.schemas.analytics_question_answering import (
    AnalyticsQuestionFailed,
    AnalyticsQuestionFailureReasonCode,
    AnalyticsQuestionRequest,
    AnalyticsQuestionResponse,
)
from app.services.analytics_query_execution_service import SessionFactory
from app.services.analytics_question_answering_service import (
    answer_analytics_question,
    build_analytics_question_failure_response,
)
from app.services.analytics_question_parsing_service import BUSINESS_TIMEZONE


router = APIRouter(prefix="/analytics", tags=["智能问数"])


@dataclass(frozen=True)
class AnalyticsQuestionRuntime:
    """保存一次生产问数所需的模型配置和可选 reader 工厂。"""

    client: OpenAI
    model_name: str
    session_factory: SessionFactory | None = None


def get_analytics_request_at() -> datetime:
    """生成一次带业务时区的可信服务端请求时间。"""
    return datetime.now(ZoneInfo(BUSINESS_TIMEZONE))


def get_analytics_question_runtime(
    app_runtime: Annotated[AppRuntime, Depends(get_app_runtime)],
) -> AnalyticsQuestionRuntime:
    """从进程级 Runtime 取得正式问数所需的共享资源。"""
    return AnalyticsQuestionRuntime(
        client=app_runtime.deepseek_client,
        model_name=app_runtime.settings.deepseek_model,
        session_factory=app_runtime.analytics_reader_session_factory,
    )


@router.post(
    "/questions",
    response_model=AnalyticsQuestionResponse,
    responses={
        status.HTTP_503_SERVICE_UNAVAILABLE: {
            "model": AnalyticsQuestionFailed,
            "description": "智能问数本次未能安全完成",
        },
    },
)
def ask_analytics_question(
    request: AnalyticsQuestionRequest,
    response: Response,
    request_at: Annotated[datetime, Depends(get_analytics_request_at)],
    runtime: Annotated[
        AnalyticsQuestionRuntime | None,
        Depends(get_analytics_question_runtime),
    ],
) -> AnalyticsQuestionResponse:
    """接收一个自然语言问题并返回四类公共问数结果之一。"""
    if runtime is None:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return build_analytics_question_failure_response(
            reason_code=AnalyticsQuestionFailureReasonCode.SERVICE_UNAVAILABLE,
            request_at=request_at,
        )

    result = answer_analytics_question(
        question=request.question,
        request_at=request_at,
        client=runtime.client,
        model_name=runtime.model_name,
        session_factory=runtime.session_factory,
    )
    if isinstance(result, AnalyticsQuestionFailed):
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return result
