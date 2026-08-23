from enum import StrEnum
from typing import Annotated, Literal, Self

from pydantic import AwareDatetime, Field, model_validator

from app.schemas.analytics_answer import AnalyticsAnswerSucceeded
from app.schemas.analytics_query import (
    ClarificationField,
    ClarifyReasonCode,
    RefuseReasonCode,
    StrictContractModel,
)


class AnalyticsQuestionFailureReasonCode(StrEnum):
    """定义公共问数响应允许暴露的粗粒度系统失败原因。"""

    # 问数服务不可用
    SERVICE_UNAVAILABLE = "service_unavailable"
    # 自然语言问题解析失败
    QUESTION_PARSING_FAILED = "question_parsing_failed"
    # SQL 候选生成失败
    SQL_GENERATION_FAILED = "sql_generation_failed"
    # SQL 安全校验失败
    SQL_VALIDATION_FAILED = "sql_validation_failed"
    # 查询执行失败
    QUERY_EXECUTION_FAILED = "query_execution_failed"
    # 回答构建失败
    ANSWER_BUILDING_FAILED = "answer_building_failed"


class AnalyticsQuestionRequest(StrictContractModel):
    """定义智能问数公共接口的最小请求合同。"""

    question: str = Field(max_length=1000)

    @model_validator(mode="after")
    def validate_after(self) -> Self:
        question = self.question.strip()
        if not question:
            raise ValueError("question 去除首尾空白后不能为空")
        self.question = question
        return self


class AnalyticsQuestionClarificationRequired(StrictContractModel):
    """定义需要调用方补充业务条件的公共响应。"""

    status: Literal["clarification_required"]
    request_at: AwareDatetime
    reason_code: ClarifyReasonCode
    clarification_fields: tuple[ClarificationField, ...] = Field(min_length=1)
    message: str

    @model_validator(mode="after")
    def validate_after(self) -> Self:
        if not self.message.strip():
            raise ValueError("message 不能为空或纯空白")
        return self


class AnalyticsQuestionRefused(StrictContractModel):
    """定义问题越过当前业务或安全边界的公共响应。"""

    status: Literal["refused"]
    request_at: AwareDatetime
    reason_code: RefuseReasonCode
    message: str

    @model_validator(mode="after")
    def validate_after(self) -> Self:
        if not self.message.strip():
            raise ValueError("message 不能为空或纯空白")
        return self


class AnalyticsQuestionFailed(StrictContractModel):
    """定义系统未能安全完成问数处理的公共响应。"""

    status: Literal["failed"]
    request_at: AwareDatetime
    reason_code: AnalyticsQuestionFailureReasonCode
    message: str

    @model_validator(mode="after")
    def validate_after(self) -> Self:
        if not self.message.strip():
            raise ValueError("message 不能为空或纯空白")
        return self


AnalyticsQuestionResponse = Annotated[
    AnalyticsAnswerSucceeded
    | AnalyticsQuestionClarificationRequired
    | AnalyticsQuestionRefused
    | AnalyticsQuestionFailed,
    Field(discriminator="status"),
]
