"""提供智能问数公共 HTTP 路由及其生产运行依赖。"""

from dataclasses import dataclass
from datetime import datetime
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Request, Response, status
from openai import OpenAI

from app.api.dependencies import get_app_runtime
from app.core.runtime import AppRuntime
from app.core.model_reliability import (
    DEFAULT_MODEL_RETRY_POLICY,
    ModelRetryPolicy,
)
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
    retry_policy: ModelRetryPolicy = DEFAULT_MODEL_RETRY_POLICY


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
        retry_policy=app_runtime.model_retry_policy,
    )


def _set_request_outcome(
    request: Request,
    result: AnalyticsQuestionResponse,
) -> None:
    """把受控问数结果写入本次请求状态，供外层日志中间件读取。"""
    request.state.business_status = result.status
    if isinstance(result, AnalyticsQuestionFailed):
        request.state.failure_reason_code = result.reason_code.value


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
    payload: AnalyticsQuestionRequest,
    http_request: Request,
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
        result = build_analytics_question_failure_response(
            reason_code=AnalyticsQuestionFailureReasonCode.SERVICE_UNAVAILABLE,
            request_at=request_at,
        )
        _set_request_outcome(http_request, result)
        return result

    result = answer_analytics_question(
        question=payload.question,
        request_at=request_at,
        client=runtime.client,
        model_name=runtime.model_name,
        session_factory=runtime.session_factory,
        retry_policy=runtime.retry_policy,
    )
    _set_request_outcome(http_request, result)
    if isinstance(result, AnalyticsQuestionFailed):
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return result
