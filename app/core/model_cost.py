"""定义模型 Token 用量、版本化价格快照和成本估算合同。"""

from datetime import datetime, time
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum
from typing import Literal, Self
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, model_validator


TOKENS_PER_MILLION = Decimal("1000000")
COST_PRECISION_CNY = Decimal("0.00000001")


class StrictFrozenModel(BaseModel):
    """为成本计算合同提供严格且不可变的公共基类。"""

    model_config = ConfigDict(extra="forbid", frozen=True)


class PricingTier(StrEnum):
    """定义本次模型调用适用的价格时段。"""

    # 非高峰：使用价格快照基础单价
    OFF_PEAK = "off_peak"
    # 高峰：使用价格快照中声明的高峰倍率
    PEAK = "peak"


class CostEstimateBasis(StrEnum):
    """定义成本估算所依据的 Token 完整程度。"""

    # 供应商返回完整缓存命中/未命中拆分
    PROVIDER_CACHE_BREAKDOWN = "provider_cache_breakdown"
    # 缺少缓存拆分，把全部输入按缓存未命中计算保守上界
    CACHE_MISS_UPPER_BOUND = "cache_miss_upper_bound"
    # 调用失败、用量缺失或字段不自洽，无法估算
    UNAVAILABLE = "unavailable"


class PeakPricingWindow(StrictFrozenModel):
    """定义同一天内左闭右开的高峰时间窗口。"""

    start: time
    end: time

    @model_validator(mode="after")
    def validate_window(self) -> Self:
        """当前价格快照只接受不跨自然日的时间窗口。"""
        if self.start >= self.end:
            raise ValueError("高峰窗口 start 必须早于 end")
        return self


class ModelTokenUsage(StrictFrozenModel):
    """保存供应商正常响应报告的 Token 用量事实。"""

    prompt_tokens: int = Field(ge=0)
    prompt_cache_hit_tokens: int | None = Field(default=None, ge=0)
    prompt_cache_miss_tokens: int | None = Field(default=None, ge=0)
    completion_tokens: int = Field(ge=0)
    reasoning_tokens: int | None = Field(default=None, ge=0)
    total_tokens: int = Field(ge=0)

    @model_validator(mode="after")
    def validate_token_relations(self) -> Self:
        """验证总量关系，并要求缓存命中与未命中字段同时存在或同时缺失。"""
        if self.total_tokens != self.prompt_tokens + self.completion_tokens:
            raise ValueError("total_tokens 必须等于 prompt_tokens + completion_tokens")
        if (
            self.reasoning_tokens is not None
            and self.reasoning_tokens > self.completion_tokens
        ):
            raise ValueError("reasoning_tokens 不能大于 completion_tokens")

        cache_values = (
            self.prompt_cache_hit_tokens,
            self.prompt_cache_miss_tokens,
        )
        if (cache_values[0] is None) != (cache_values[1] is None):
            raise ValueError("缓存命中与未命中 Token 必须同时存在或同时缺失")
        if (
            cache_values[0] is not None
            and cache_values[1] is not None
            and self.prompt_tokens != cache_values[0] + cache_values[1]
        ):
            raise ValueError("prompt_tokens 必须等于缓存命中与未命中 Token 之和")
        return self


class ModelPricingSnapshot(StrictFrozenModel):
    """保存可版本化、可审计的单模型人民币价格规则。"""

    version: str = Field(min_length=1)
    model_name: str = Field(min_length=1)
    currency: Literal["CNY"] = "CNY"
    timezone: str = Field(min_length=1)
    cache_hit_input_price_per_million: Decimal = Field(ge=0)
    cache_miss_input_price_per_million: Decimal = Field(ge=0)
    output_price_per_million: Decimal = Field(ge=0)
    peak_multiplier: Decimal = Field(ge=1)
    peak_windows: tuple[PeakPricingWindow, ...]


class ModelCostEstimate(StrictFrozenModel):
    """保存一次物理模型调用的成本估算结果。"""

    pricing_version: str | None = Field(default=None, min_length=1)
    pricing_tier: PricingTier | None = None
    cost_estimate_basis: CostEstimateBasis
    estimated_cost_cny: Decimal | None = Field(default=None, ge=0)
    cost_estimate_complete: bool

    @model_validator(mode="after")
    def validate_estimate_state(self) -> Self:
        """保证估算依据、金额存在性和完整标记相互一致。"""
        if self.cost_estimate_basis == CostEstimateBasis.UNAVAILABLE:
            if self.estimated_cost_cny is not None:
                raise ValueError("无法估算时 estimated_cost_cny 必须为 None")
            if self.cost_estimate_complete:
                raise ValueError("无法估算时 cost_estimate_complete 必须为 false")
            if (self.pricing_version is None) != (self.pricing_tier is None):
                raise ValueError("无法估算时价格版本和时段必须同时存在或同时缺失")
            return self

        if self.pricing_version is None or self.pricing_tier is None:
            raise ValueError("存在成本估算时价格版本和时段必须存在")
        if self.estimated_cost_cny is None:
            raise ValueError("存在估算依据时 estimated_cost_cny 必须存在")
        expected_complete = (
            self.cost_estimate_basis
            == CostEstimateBasis.PROVIDER_CACHE_BREAKDOWN
        )
        if self.cost_estimate_complete != expected_complete:
            raise ValueError("成本完整标记与估算依据不一致")
        return self


DEEPSEEK_V4_FLASH_CNY_PRICING = ModelPricingSnapshot(
    version="deepseek-v4-cny-2026-08-17",
    model_name="deepseek-v4-flash",
    timezone="Asia/Shanghai",
    cache_hit_input_price_per_million=Decimal("0.02"),
    cache_miss_input_price_per_million=Decimal("1.00"),
    output_price_per_million=Decimal("2.00"),
    peak_multiplier=Decimal("2"),
    peak_windows=(
        PeakPricingWindow(start=time(9, 0), end=time(12, 0)),
        PeakPricingWindow(start=time(14, 0), end=time(18, 0)),
    ),
)


def estimate_model_call_cost(
    *,
    usage: ModelTokenUsage | None,
    called_at: datetime,
    pricing: ModelPricingSnapshot,
) -> ModelCostEstimate:
    """根据供应商用量、调用时间和价格快照估算一次调用成本。"""
    version = pricing.version
    if called_at.tzinfo is None or called_at.utcoffset() is None:
        raise ValueError("called_at 必须包含时区")

    local_time = called_at.astimezone(ZoneInfo(pricing.timezone)).time()
    if any(
        window.start <= local_time < window.end
        for window in pricing.peak_windows
    ):
        pricing_tier = PricingTier.PEAK
        pricing_peak_multiplier = pricing.peak_multiplier
    else:
        pricing_tier = PricingTier.OFF_PEAK
        pricing_peak_multiplier = Decimal("1")

    if usage is None:
        return ModelCostEstimate(
            pricing_version=version,
            pricing_tier=pricing_tier,
            cost_estimate_basis=CostEstimateBasis.UNAVAILABLE,
            estimated_cost_cny=None,
            cost_estimate_complete=False,
        )

    if (
        usage.prompt_cache_hit_tokens is not None
        and usage.prompt_cache_miss_tokens is not None
    ):
        hit_cost = (
            Decimal(usage.prompt_cache_hit_tokens)
            * pricing.cache_hit_input_price_per_million
            / TOKENS_PER_MILLION
            * pricing_peak_multiplier
        )
        miss_cost = (
            Decimal(usage.prompt_cache_miss_tokens)
            * pricing.cache_miss_input_price_per_million
            / TOKENS_PER_MILLION
            * pricing_peak_multiplier
        )
        cost_estimate_basis = CostEstimateBasis.PROVIDER_CACHE_BREAKDOWN
        cost_estimate_complete = True
    else:
        hit_cost = Decimal("0")
        miss_cost = (
            Decimal(usage.prompt_tokens)
            * pricing.cache_miss_input_price_per_million
            / TOKENS_PER_MILLION
            * pricing_peak_multiplier
        )
        cost_estimate_basis = CostEstimateBasis.CACHE_MISS_UPPER_BOUND
        cost_estimate_complete = False
    output_cost = (
        Decimal(usage.completion_tokens)
        * pricing.output_price_per_million
        / TOKENS_PER_MILLION
        * pricing_peak_multiplier
    )
    cost = hit_cost + miss_cost + output_cost
    estimated_cost_cny = cost.quantize(
        COST_PRECISION_CNY,
        rounding=ROUND_HALF_UP,
    )
    return ModelCostEstimate(
        pricing_version=version,
        pricing_tier=pricing_tier,
        cost_estimate_basis=cost_estimate_basis,
        estimated_cost_cny=estimated_cost_cny,
        cost_estimate_complete=cost_estimate_complete,
    )
