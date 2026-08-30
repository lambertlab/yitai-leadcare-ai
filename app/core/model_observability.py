"""提供模型调用级观测、Token 提取和请求级用量汇总。"""

import logging
from contextvars import ContextVar, Token
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from enum import StrEnum
from time import perf_counter
from typing import Callable, Literal, Self, TypeVar

from pydantic import Field, model_validator

from app.core.logging_config import MODEL_LOGGER_NAME
from app.core.model_cost import (
    CostEstimateBasis,
    DEEPSEEK_V4_FLASH_CNY_PRICING,
    ModelCostEstimate,
    ModelPricingSnapshot,
    ModelTokenUsage,
    StrictFrozenModel,
    estimate_model_call_cost,
)


MODEL_CALL_COMPLETED_EVENT = "model_call_completed"
MODEL_PROVIDER_NAME = "deepseek"
MODEL_OPERATION_NAME = "chat"


class ModelCallStage(StrEnum):
    """定义三个生产模型调用点的稳定业务阶段。"""

    # 问题解析：自然语言问题收束为查询、澄清或拒绝决策
    QUESTION_PARSING = "question_parsing"
    # SQL 生成：受控查询意图生成未经安全校验的 SQL 候选
    SQL_GENERATION = "sql_generation"
    # 线索草稿生成：生成不直接写入核心业务数据的整理草稿
    LEAD_DRAFT_GENERATION = "lead_draft_generation"


class ModelCallStatus(StrEnum):
    """定义一次物理模型调用是否取得正常供应商响应。"""

    SUCCEEDED = "succeeded"
    FAILED = "failed"


class ModelCallObservation(StrictFrozenModel):
    """保存一次物理模型调用可以安全记录的观测事实。"""

    stage: ModelCallStage
    provider_name: Literal["deepseek"] = MODEL_PROVIDER_NAME
    operation_name: Literal["chat"] = MODEL_OPERATION_NAME
    requested_model: str = Field(min_length=1)
    response_model: str | None = Field(default=None, min_length=1)
    status: ModelCallStatus
    duration_ms: float = Field(ge=0)
    usage: ModelTokenUsage | None = None
    cost_estimate: ModelCostEstimate
    exception_type: str | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def validate_status_evidence(self) -> Self:
        """保证调用结果与正常响应、用量和异常类型不矛盾。"""
        if self.status == ModelCallStatus.FAILED:
            if self.response_model is not None or self.usage is not None:
                raise ValueError("调用失败时不能声明响应模型或正常用量")
            if self.exception_type is None:
                raise ValueError("调用失败时 exception_type 必须存在")
            return self

        if self.exception_type is not None:
            raise ValueError("调用成功时 exception_type 必须为 None")
        return self


class ModelRequestUsageSummary(StrictFrozenModel):
    """保存一次 HTTP 请求中所有物理模型调用的安全汇总。"""

    model_call_count: int = Field(ge=0)
    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)
    total_tokens: int | None = Field(default=None, ge=0)
    estimated_cost_cny: Decimal | None = Field(default=None, ge=0)
    model_usage_complete: bool
    cost_estimate_complete: bool


@dataclass
class _ModelRequestUsageAccumulator:
    """在一个请求上下文中累计已知用量，并保留未知边界。"""

    model_call_count: int = 0
    known_usage_call_count: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    known_cost_call_count: int = 0
    estimated_cost_cny: Decimal = Decimal("0")
    model_usage_complete: bool = True
    cost_estimate_complete: bool = True

    def add(self, observation: ModelCallObservation) -> None:
        """把一次调用加入当前请求，未知值不伪装成零。"""
        self.model_call_count += 1

        if observation.usage is None:
            self.model_usage_complete = False
        else:
            self.known_usage_call_count += 1
            self.input_tokens += observation.usage.prompt_tokens
            self.output_tokens += observation.usage.completion_tokens
            self.total_tokens += observation.usage.total_tokens

        estimated_cost = observation.cost_estimate.estimated_cost_cny
        if estimated_cost is None:
            self.cost_estimate_complete = False
        else:
            self.known_cost_call_count += 1
            self.estimated_cost_cny += estimated_cost

        if not observation.cost_estimate.cost_estimate_complete:
            self.cost_estimate_complete = False

    def snapshot(self) -> ModelRequestUsageSummary:
        """生成不会再随后续调用变化的严格请求汇总。"""
        if self.model_call_count == 0:
            return ModelRequestUsageSummary(
                model_call_count=0,
                input_tokens=0,
                output_tokens=0,
                total_tokens=0,
                estimated_cost_cny=Decimal("0"),
                model_usage_complete=True,
                cost_estimate_complete=True,
            )

        has_known_usage = self.known_usage_call_count > 0
        has_known_cost = self.known_cost_call_count > 0
        return ModelRequestUsageSummary(
            model_call_count=self.model_call_count,
            input_tokens=self.input_tokens if has_known_usage else None,
            output_tokens=self.output_tokens if has_known_usage else None,
            total_tokens=self.total_tokens if has_known_usage else None,
            estimated_cost_cny=(
                self.estimated_cost_cny if has_known_cost else None
            ),
            model_usage_complete=self.model_usage_complete,
            cost_estimate_complete=self.cost_estimate_complete,
        )


_MODEL_REQUEST_USAGE_CONTEXT: ContextVar[
    _ModelRequestUsageAccumulator | None
] = ContextVar("model_request_usage", default=None)


def bind_model_request_usage() -> Token[_ModelRequestUsageAccumulator | None]:
    """为当前 HTTP 请求绑定一个全新的模型用量累计器。"""
    return _MODEL_REQUEST_USAGE_CONTEXT.set(_ModelRequestUsageAccumulator())


def get_model_request_usage_summary() -> ModelRequestUsageSummary:
    """读取当前请求的模型用量快照；未绑定时返回零调用。"""
    accumulator = _MODEL_REQUEST_USAGE_CONTEXT.get()
    if accumulator is None:
        return ModelRequestUsageSummary(
            model_call_count=0,
            input_tokens=0,
            output_tokens=0,
            total_tokens=0,
            estimated_cost_cny=Decimal("0"),
            model_usage_complete=True,
            cost_estimate_complete=True,
        )
    return accumulator.snapshot()


def reset_model_request_usage(
    token: Token[_ModelRequestUsageAccumulator | None],
) -> None:
    """恢复绑定前的请求用量上下文，避免污染后续请求。"""
    _MODEL_REQUEST_USAGE_CONTEXT.reset(token)


MODEL_PRICING_BY_REQUEST_MODEL: dict[str, ModelPricingSnapshot] = {
    DEEPSEEK_V4_FLASH_CNY_PRICING.model_name: (
        DEEPSEEK_V4_FLASH_CNY_PRICING
    ),
}

model_logger = logging.getLogger(MODEL_LOGGER_NAME)
ResponseT = TypeVar("ResponseT")


def extract_model_token_usage(response: object) -> ModelTokenUsage | None:
    """把 OpenAI-compatible usage 收束为严格合同，异常字段返回未知。"""
    usage = getattr(response, "usage", None)
    if usage is None:
        return None

    completion_details = getattr(
        usage,
        "completion_tokens_details",
        None,
    )
    reasoning_tokens = getattr(
        completion_details,
        "reasoning_tokens",
        None,
    )
    try:
        return ModelTokenUsage(
            prompt_tokens=getattr(usage, "prompt_tokens"),
            prompt_cache_hit_tokens=getattr(
                usage,
                "prompt_cache_hit_tokens",
                None,
            ),
            prompt_cache_miss_tokens=getattr(
                usage,
                "prompt_cache_miss_tokens",
                None,
            ),
            completion_tokens=getattr(usage, "completion_tokens"),
            reasoning_tokens=reasoning_tokens,
            total_tokens=getattr(usage, "total_tokens"),
        )
    except Exception:
        return None


def _unavailable_cost_estimate() -> ModelCostEstimate:
    """构造连价格快照也不可用时的安全未知结果。"""
    return ModelCostEstimate(
        pricing_version=None,
        pricing_tier=None,
        cost_estimate_basis=CostEstimateBasis.UNAVAILABLE,
        estimated_cost_cny=None,
        cost_estimate_complete=False,
    )


def _estimate_cost_safely(
    *,
    usage: ModelTokenUsage | None,
    called_at: datetime,
    requested_model: str,
) -> ModelCostEstimate:
    """价格缺失或估算异常时返回未知，不能破坏模型业务调用。"""
    pricing = MODEL_PRICING_BY_REQUEST_MODEL.get(requested_model)
    if pricing is None:
        return _unavailable_cost_estimate()
    try:
        return estimate_model_call_cost(
            usage=usage,
            called_at=called_at,
            pricing=pricing,
        )
    except Exception:
        return _unavailable_cost_estimate()


def _observation_log_fields(
    observation: ModelCallObservation,
) -> dict[str, object]:
    """把严格观测对象映射成已确认的低基数日志字段。"""
    fields: dict[str, object] = {
        "event": MODEL_CALL_COMPLETED_EVENT,
        "model_call_stage": observation.stage.value,
        "model_call_status": observation.status.value,
        "gen_ai.provider.name": observation.provider_name,
        "gen_ai.operation.name": observation.operation_name,
        "gen_ai.request.model": observation.requested_model,
        "duration_ms": observation.duration_ms,
        "cost_estimate_basis": (
            observation.cost_estimate.cost_estimate_basis.value
        ),
        "cost_estimate_complete": (
            observation.cost_estimate.cost_estimate_complete
        ),
    }
    if observation.response_model is not None:
        fields["gen_ai.response.model"] = observation.response_model
    if observation.usage is not None:
        fields["gen_ai.usage.input_tokens"] = (
            observation.usage.prompt_tokens
        )
        fields["gen_ai.usage.output_tokens"] = (
            observation.usage.completion_tokens
        )
        fields["gen_ai.usage.total_tokens"] = observation.usage.total_tokens
        if observation.usage.prompt_cache_hit_tokens is not None:
            fields["gen_ai.usage.cache_read.input_tokens"] = (
                observation.usage.prompt_cache_hit_tokens
            )
        if observation.usage.prompt_cache_miss_tokens is not None:
            fields["deepseek.usage.cache_miss.input_tokens"] = (
                observation.usage.prompt_cache_miss_tokens
            )
        if observation.usage.reasoning_tokens is not None:
            fields["gen_ai.usage.reasoning.output_tokens"] = (
                observation.usage.reasoning_tokens
            )

    cost_estimate = observation.cost_estimate
    if cost_estimate.pricing_version is not None:
        fields["pricing_version"] = cost_estimate.pricing_version
    if cost_estimate.pricing_tier is not None:
        fields["pricing_tier"] = cost_estimate.pricing_tier.value
    if cost_estimate.estimated_cost_cny is not None:
        fields["estimated_cost_cny"] = cost_estimate.estimated_cost_cny
    if observation.exception_type is not None:
        fields["exception_type"] = observation.exception_type
    return fields


def _publish_observation_safely(
    observation: ModelCallObservation,
) -> None:
    """累计和日志任一失败都不能改变原模型调用结果。"""
    accumulator = _MODEL_REQUEST_USAGE_CONTEXT.get()
    if accumulator is not None:
        try:
            accumulator.add(observation)
        except Exception:
            pass

    try:
        model_logger.log(
            logging.INFO
            if observation.status == ModelCallStatus.SUCCEEDED
            else logging.WARNING,
            MODEL_CALL_COMPLETED_EVENT,
            extra=_observation_log_fields(observation),
        )
    except Exception:
        pass


def _utc_now() -> datetime:
    """返回带时区的 UTC 调用时间，便于测试替换。"""
    return datetime.now(timezone.utc)


def execute_observed_chat_completion(
    *,
    stage: ModelCallStage,
    requested_model: str,
    call: Callable[[], ResponseT],
) -> ResponseT:
    """执行一次真实 Chat Completions 调用并安全记录调用级事实。"""
    called_at = _utc_now()
    started_at = perf_counter()
    try:
        response = call()
    except Exception as error:
        try:
            observation = ModelCallObservation(
                stage=stage,
                requested_model=requested_model,
                response_model=None,
                status=ModelCallStatus.FAILED,
                duration_ms=round(
                    (perf_counter() - started_at) * 1000,
                    2,
                ),
                usage=None,
                cost_estimate=_estimate_cost_safely(
                    usage=None,
                    called_at=called_at,
                    requested_model=requested_model,
                ),
                exception_type=type(error).__name__,
            )
            _publish_observation_safely(observation)
        except Exception:
            pass
        raise

    try:
        response_model = getattr(response, "model", None)
        if not isinstance(response_model, str) or not response_model.strip():
            response_model = None
        usage = extract_model_token_usage(response)
        observation = ModelCallObservation(
            stage=stage,
            requested_model=requested_model,
            response_model=response_model,
            status=ModelCallStatus.SUCCEEDED,
            duration_ms=round(
                (perf_counter() - started_at) * 1000,
                2,
            ),
            usage=usage,
            cost_estimate=_estimate_cost_safely(
                usage=usage,
                called_at=called_at,
                requested_model=requested_model,
            ),
            exception_type=None,
        )
        _publish_observation_safely(observation)
    except Exception:
        pass
    return response
