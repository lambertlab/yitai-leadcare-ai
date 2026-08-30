from datetime import datetime
from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.core.model_cost import (
    CostEstimateBasis,
    DEEPSEEK_V4_FLASH_CNY_PRICING,
    ModelTokenUsage,
    PricingTier,
    estimate_model_call_cost,
)


def _complete_usage() -> ModelTokenUsage:
    """构造缓存拆分完整且可人工核算的固定用量。"""
    return ModelTokenUsage(
        prompt_tokens=1000,
        prompt_cache_hit_tokens=600,
        prompt_cache_miss_tokens=400,
        completion_tokens=200,
        total_tokens=1200,
    )


def test_off_peak_cost_uses_provider_cache_breakdown() -> None:
    estimate = estimate_model_call_cost(
        usage=_complete_usage(),
        called_at=datetime.fromisoformat("2026-08-28T08:30:00+08:00"),
        pricing=DEEPSEEK_V4_FLASH_CNY_PRICING,
    )

    assert estimate.pricing_tier == PricingTier.OFF_PEAK
    assert (
        estimate.cost_estimate_basis
        == CostEstimateBasis.PROVIDER_CACHE_BREAKDOWN
    )
    assert estimate.estimated_cost_cny == Decimal("0.00081200")
    assert estimate.cost_estimate_complete is True


def test_peak_cost_applies_snapshot_multiplier() -> None:
    estimate = estimate_model_call_cost(
        usage=_complete_usage(),
        called_at=datetime.fromisoformat("2026-08-28T14:00:00+08:00"),
        pricing=DEEPSEEK_V4_FLASH_CNY_PRICING,
    )

    assert estimate.pricing_tier == PricingTier.PEAK
    assert estimate.estimated_cost_cny == Decimal("0.00162400")


def test_missing_cache_breakdown_returns_conservative_upper_bound() -> None:
    usage = ModelTokenUsage(
        prompt_tokens=1000,
        completion_tokens=200,
        total_tokens=1200,
    )

    estimate = estimate_model_call_cost(
        usage=usage,
        called_at=datetime.fromisoformat("2026-08-28T12:00:00+08:00"),
        pricing=DEEPSEEK_V4_FLASH_CNY_PRICING,
    )

    assert estimate.pricing_tier == PricingTier.OFF_PEAK
    assert (
        estimate.cost_estimate_basis
        == CostEstimateBasis.CACHE_MISS_UPPER_BOUND
    )
    assert estimate.estimated_cost_cny == Decimal("0.00140000")
    assert estimate.cost_estimate_complete is False


def test_missing_usage_returns_unknown_instead_of_zero() -> None:
    estimate = estimate_model_call_cost(
        usage=None,
        called_at=datetime.fromisoformat("2026-08-28T10:00:00+08:00"),
        pricing=DEEPSEEK_V4_FLASH_CNY_PRICING,
    )

    assert estimate.pricing_tier == PricingTier.PEAK
    assert estimate.cost_estimate_basis == CostEstimateBasis.UNAVAILABLE
    assert estimate.estimated_cost_cny is None
    assert estimate.cost_estimate_complete is False


@pytest.mark.parametrize(
    ("called_at", "expected_tier"),
    (
        ("2026-08-28T08:59:59+08:00", PricingTier.OFF_PEAK),
        ("2026-08-28T09:00:00+08:00", PricingTier.PEAK),
        ("2026-08-28T12:00:00+08:00", PricingTier.OFF_PEAK),
        ("2026-08-28T14:00:00+08:00", PricingTier.PEAK),
        ("2026-08-28T18:00:00+08:00", PricingTier.OFF_PEAK),
    ),
)
def test_peak_windows_are_left_closed_and_right_open(
    called_at: str,
    expected_tier: PricingTier,
) -> None:
    estimate = estimate_model_call_cost(
        usage=None,
        called_at=datetime.fromisoformat(called_at),
        pricing=DEEPSEEK_V4_FLASH_CNY_PRICING,
    )

    assert estimate.pricing_tier == expected_tier


def test_call_time_is_converted_to_snapshot_timezone() -> None:
    estimate = estimate_model_call_cost(
        usage=None,
        called_at=datetime.fromisoformat("2026-08-28T01:00:00+00:00"),
        pricing=DEEPSEEK_V4_FLASH_CNY_PRICING,
    )

    assert estimate.pricing_tier == PricingTier.PEAK


def test_call_time_requires_timezone() -> None:
    with pytest.raises(ValueError, match="时区"):
        estimate_model_call_cost(
            usage=None,
            called_at=datetime.fromisoformat("2026-08-28T09:00:00"),
            pricing=DEEPSEEK_V4_FLASH_CNY_PRICING,
        )


def test_usage_rejects_inconsistent_totals() -> None:
    with pytest.raises(ValidationError, match="total_tokens"):
        ModelTokenUsage(
            prompt_tokens=1000,
            prompt_cache_hit_tokens=600,
            prompt_cache_miss_tokens=400,
            completion_tokens=200,
            total_tokens=999,
        )
