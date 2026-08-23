"""提供智能问数公共 HTTP 路由及其生产运行依赖。"""

import os
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Response, status
from openai import OpenAI

from app.core.deepseek import get_deepseek_client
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


DEFAULT_DEEPSEEK_MODEL = "deepseek-v4-flash"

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


def get_analytics_question_runtime() -> AnalyticsQuestionRuntime | None:
    """从服务端环境创建问数运行依赖，失败时返回不可用信号。"""
    try:
        client = get_deepseek_client()
        model_name = os.getenv("DEEPSEEK_MODEL", DEFAULT_DEEPSEEK_MODEL)
    except Exception:
        return None

    if not model_name.strip():
        return None

    return AnalyticsQuestionRuntime(
        client=client,
        model_name=model_name,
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
