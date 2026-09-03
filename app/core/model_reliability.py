"""定义模型调用失败分类与有限重试策略的核心合同。"""

from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from enum import StrEnum
from math import isfinite

from openai import APIConnectionError, APIStatusError, APITimeoutError


class ModelFailureReasonCode(StrEnum):
    """定义模型 attempt 失败时的稳定内部原因编码。"""

    # 模型调用等待超时：单次 attempt 的网络阶段超过等待边界
    TIMEOUT = "timeout"
    # 模型服务连接异常：DNS、TLS、连接建立或连接重置等网络错误
    CONNECTION_ERROR = "connection_error"
    # 模型服务限速：供应商返回 HTTP 429
    RATE_LIMITED = "rate_limited"
    # 模型供应商服务异常：供应商返回暂时性 500/502/503/504
    PROVIDER_SERVER_ERROR = "provider_server_error"
    # 模型请求不合法：供应商返回 HTTP 400 或 422
    INVALID_REQUEST = "invalid_request"
    # 模型认证失败：供应商返回 HTTP 401
    AUTHENTICATION_FAILED = "authentication_failed"
    # 模型账户余额不足：供应商返回 HTTP 402
    INSUFFICIENT_BALANCE = "insufficient_balance"
    # 模型权限不足：供应商返回 HTTP 403
    PERMISSION_DENIED = "permission_denied"
    # 模型资源不存在：供应商返回 HTTP 404
    RESOURCE_NOT_FOUND = "resource_not_found"
    # 未归类供应商错误：当前合同无法证明可以安全重试
    UNKNOWN_PROVIDER_ERROR = "unknown_provider_error"


class ModelRetryDecision(StrEnum):
    """定义一次失败 attempt 结束后的稳定重试决定。"""

    # 已安排重试：失败可重试、仍有次数且等待没有超过预算
    SCHEDULED = "scheduled"
    # 不可重试：失败矩阵要求立即停止
    NON_RETRYABLE = "non_retryable"
    # 尝试次数已耗尽：失败可重试，但当前已经是最后一次 attempt
    ATTEMPTS_EXHAUSTED = "attempts_exhausted"
    # 等待要求超过预算：供应商要求等待超过本次请求可承担上限
    RETRY_DELAY_EXCEEDS_BUDGET = "retry_delay_exceeds_budget"


class ModelRetryDelaySource(StrEnum):
    """定义确实安排重试时的等待时间来源。"""

    # 应用退避策略：基础等待加内部抖动
    POLICY_BACKOFF = "policy_backoff"
    # 供应商等待指示：使用有效且没有超过预算的 Retry-After
    PROVIDER_RETRY_AFTER = "provider_retry_after"


@dataclass(frozen=True)
class ModelFailureClassification:
    """保存失败原因和该类失败是否具备有限重试资格。"""

    reason_code: ModelFailureReasonCode
    retryable: bool


@dataclass(frozen=True)
class ModelRetryPolicy:
    """保存一次逻辑模型调用采用的有限重试参数。"""

    max_attempts: int = 2
    base_delay_seconds: float = 0.5
    max_delay_seconds: float = 5.0
    jitter_max_seconds: float = 0.25


@dataclass(frozen=True)
class ModelRetryPlan:
    """保存一次失败 attempt 的分类和下一步决定。"""

    classification: ModelFailureClassification
    decision: ModelRetryDecision
    delay_seconds: float | None = None
    delay_source: ModelRetryDelaySource | None = None


DEFAULT_MODEL_RETRY_POLICY = ModelRetryPolicy()


MODEL_FAILURE_POLICY_BY_STATUS_CODE: dict[
    int,
    tuple[ModelFailureReasonCode, bool],
] = {
    408: (ModelFailureReasonCode.TIMEOUT, True),
    429: (ModelFailureReasonCode.RATE_LIMITED, True),
    500: (ModelFailureReasonCode.PROVIDER_SERVER_ERROR, True),
    502: (ModelFailureReasonCode.PROVIDER_SERVER_ERROR, True),
    503: (ModelFailureReasonCode.PROVIDER_SERVER_ERROR, True),
    504: (ModelFailureReasonCode.PROVIDER_SERVER_ERROR, True),
    400: (ModelFailureReasonCode.INVALID_REQUEST, False),
    422: (ModelFailureReasonCode.INVALID_REQUEST, False),
    401: (ModelFailureReasonCode.AUTHENTICATION_FAILED, False),
    402: (ModelFailureReasonCode.INSUFFICIENT_BALANCE, False),
    403: (ModelFailureReasonCode.PERMISSION_DENIED, False),
    404: (ModelFailureReasonCode.RESOURCE_NOT_FOUND, False),
}


def classify_model_call_failure(
    error: Exception,
) -> ModelFailureClassification:
    """只根据安全异常类型和 HTTP 状态分类，不读取异常原文。"""
    if isinstance(error, APITimeoutError):
        return ModelFailureClassification(
            reason_code=ModelFailureReasonCode.TIMEOUT,
            retryable=True,
        )
    if isinstance(error, APIConnectionError):
        return ModelFailureClassification(
            reason_code=ModelFailureReasonCode.CONNECTION_ERROR,
            retryable=True,
        )
    if isinstance(error, APIStatusError):
        reason_code, retryable = MODEL_FAILURE_POLICY_BY_STATUS_CODE.get(
            error.status_code,
            (ModelFailureReasonCode.UNKNOWN_PROVIDER_ERROR, False),
        )
        return ModelFailureClassification(
            reason_code=reason_code,
            retryable=retryable,
        )
    return ModelFailureClassification(
        reason_code=ModelFailureReasonCode.UNKNOWN_PROVIDER_ERROR,
        retryable=False,
    )


def _parse_retry_after_seconds(
    error: Exception,
    *,
    now: datetime,
) -> float | None:
    """安全解析 Retry-After 秒数或 HTTP 日期，无效值返回未知。"""
    if not isinstance(error, APIStatusError):
        return None
    raw_value = error.response.headers.get("retry-after")
    if raw_value is None:
        return None

    try:
        seconds = float(raw_value)
    except ValueError:
        try:
            retry_at = parsedate_to_datetime(raw_value)
            if retry_at.tzinfo is None:
                retry_at = retry_at.replace(tzinfo=timezone.utc)
            seconds = (retry_at - now).total_seconds()
        except (TypeError, ValueError, OverflowError):
            return None

    if not isfinite(seconds) or seconds <= 0:
        return None
    return seconds


def decide_model_retry(
    *,
    error: Exception,
    attempt_number: int,
    policy: ModelRetryPolicy,
    jitter_seconds: float,
    now: datetime,
) -> ModelRetryPlan:
    """按失败矩阵、剩余次数和等待预算生成确定性重试计划。"""
    classification = classify_model_call_failure(error)
    if not classification.retryable:
        return ModelRetryPlan(
            classification=classification,
            decision=ModelRetryDecision.NON_RETRYABLE,
        )
    if attempt_number >= policy.max_attempts:
        return ModelRetryPlan(
            classification=classification,
            decision=ModelRetryDecision.ATTEMPTS_EXHAUSTED,
        )

    retry_after_seconds = _parse_retry_after_seconds(error, now=now)
    if retry_after_seconds is not None:
        if retry_after_seconds > policy.max_delay_seconds:
            return ModelRetryPlan(
                classification=classification,
                decision=(
                    ModelRetryDecision.RETRY_DELAY_EXCEEDS_BUDGET
                ),
            )
        return ModelRetryPlan(
            classification=classification,
            decision=ModelRetryDecision.SCHEDULED,
            delay_seconds=retry_after_seconds,
            delay_source=ModelRetryDelaySource.PROVIDER_RETRY_AFTER,
        )

    policy_delay_seconds = min(
        policy.base_delay_seconds + jitter_seconds,
        policy.max_delay_seconds,
    )
    return ModelRetryPlan(
        classification=classification,
        decision=ModelRetryDecision.SCHEDULED,
        delay_seconds=policy_delay_seconds,
        delay_source=ModelRetryDelaySource.POLICY_BACKOFF,
    )
