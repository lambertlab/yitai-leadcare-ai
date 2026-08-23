"""定义自然语言问题解析阶段的模型候选与成功/失败合同。"""

from enum import StrEnum
from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from app.schemas.analytics_query import RouteDecision, StrictContractModel


class AnalyticsQuestionParsingFailureCode(StrEnum):
    """定义自然语言解析组件自身的五类技术失败原因。"""

    # 模型 API 调用失败，尚未取得正常响应
    MODEL_CALL_FAILED = "model_call_failed"
    # 模型响应内容为空或纯空白
    MODEL_OUTPUT_EMPTY = "model_output_empty"
    # 模型内容无法解析成 JSON
    MODEL_OUTPUT_INVALID_JSON = "model_output_invalid_json"
    # JSON 不符合 RouteDecision 合同
    ROUTE_CONTRACT_INVALID = "route_contract_invalid"
    # 合法候选在结合请求时间收束时发生非预期异常
    REQUEST_CONTEXT_RESOLUTION_FAILED = "request_context_resolution_failed"


class AnalyticsQuestionParsingCandidate(StrictContractModel):
    """保存 DeepSeek 返回的原始文本候选和实际模型名称。"""

    raw_output: str = Field(min_length=1)
    model_name: str = Field(min_length=1)

    @model_validator(mode="after")
    def validate_text_fields(self) -> Self:
        """拒绝无法作为成功候选继续解析的空白现场。"""
        if not self.raw_output.strip():
            raise ValueError("raw_output 不能是纯空白")
        if not self.model_name.strip():
            raise ValueError("model_name 不能是纯空白")
        return self


class AnalyticsQuestionParsingSucceeded(StrictContractModel):
    """保存解析成功后的原始候选、模型候选决策和最终收束决策。"""

    status: Literal["succeeded"]
    candidate: AnalyticsQuestionParsingCandidate
    candidate_decision: RouteDecision
    resolved_decision: RouteDecision


class AnalyticsQuestionParsingFailed(StrictContractModel):
    """保存解析失败原因及当时已经取得的安全失败现场。"""

    status: Literal["failed"]
    failure_code: AnalyticsQuestionParsingFailureCode
    raw_output: str | None = None
    model_name: str | None = None
    safe_message: str = Field(min_length=1)

    @model_validator(mode="after")
    def validate_failure_evidence(self) -> Self:
        """校验五类失败与当时可获得模型现场之间的对应关系。"""
        if not self.safe_message.strip():
            raise ValueError("safe_message 不能是纯空白")
        if self.model_name is not None and not self.model_name.strip():
            raise ValueError("model_name 存在时不能是纯空白")

        if self.failure_code == AnalyticsQuestionParsingFailureCode.MODEL_CALL_FAILED:
            if self.raw_output is not None:
                raise ValueError("模型调用失败时 raw_output 必须为 None")
            return self

        if self.model_name is None:
            raise ValueError("已经取得模型响应时 model_name 必须存在")

        if self.failure_code == AnalyticsQuestionParsingFailureCode.MODEL_OUTPUT_EMPTY:
            if self.raw_output is None or self.raw_output.strip():
                raise ValueError("模型空输出必须保留空字符串或纯空白 raw_output")
            return self

        if self.raw_output is None or not self.raw_output.strip():
            raise ValueError("当前解析失败必须保留非空 raw_output")
        return self


AnalyticsQuestionParsingResult = Annotated[
    AnalyticsQuestionParsingSucceeded | AnalyticsQuestionParsingFailed,
    Field(discriminator="status"),
]
