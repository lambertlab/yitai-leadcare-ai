import json
import logging
import sys
from datetime import datetime, timezone
from decimal import Decimal

from app.core.request_context import get_request_id


APPLICATION_LOGGER_NAME = "app"
REQUEST_LOGGER_NAME = "app.request"
MODEL_LOGGER_NAME = "app.model"
STRUCTURED_LOG_FIELDS = (
    "http_method",
    "http_route",
    "http_status",
    "duration_ms",
    "business_status",
    "failure_reason_code",
    "exception_type",
    "model_call_stage",
    "model_call_status",
    "model_attempt_number",
    "model_max_attempts",
    "model_failure_reason_code",
    "model_retry_decision",
    "model_retry_delay_ms",
    "model_retry_delay_source",
    "gen_ai.provider.name",
    "gen_ai.operation.name",
    "gen_ai.request.model",
    "gen_ai.response.model",
    "gen_ai.usage.input_tokens",
    "gen_ai.usage.cache_read.input_tokens",
    "deepseek.usage.cache_miss.input_tokens",
    "gen_ai.usage.output_tokens",
    "gen_ai.usage.reasoning.output_tokens",
    "gen_ai.usage.total_tokens",
    "model_call_count",
    "model_attempt_count",
    "model_retry_count",
    "model_usage_complete",
    "estimated_cost_cny",
    "pricing_version",
    "pricing_tier",
    "cost_estimate_basis",
    "cost_estimate_complete",
)


def _json_default(value: object) -> object:
    """把精确成本转换成可查询的 JSON 数值，其他未知类型仍拒绝。"""
    if isinstance(value, Decimal):
        return float(value)
    raise TypeError(f"不支持的 JSON 日志字段类型：{type(value).__name__}")


class JsonFormatter(logging.Formatter):
    """把已确认的应用日志白名单字段序列化为单行 JSON。"""

    def format(self, record: logging.LogRecord) -> str:
        timestamp = datetime.fromtimestamp(
            record.created,
            tz=timezone.utc,
        ).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        payload: dict[str, object] = {
            "timestamp": timestamp,
            "level": record.levelname,
            "logger": record.name,
            "event": getattr(record, "event", record.getMessage()),
        }

        request_id = getattr(record, "request_id", None) or get_request_id()
        if request_id is not None:
            payload["request_id"] = request_id

        for field_name in STRUCTURED_LOG_FIELDS:
            field_value = getattr(record, field_name, None)
            if field_value is not None:
                payload[field_name] = field_value

        return json.dumps(
            payload,
            ensure_ascii=False,
            separators=(",", ":"),
            default=_json_default,
        )


def setup_application_logging() -> None:
    """配置应用 JSON 日志并关闭重复的 Uvicorn 请求访问日志。"""
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())

    application_logger = logging.getLogger(APPLICATION_LOGGER_NAME)
    application_logger.handlers.clear()
    application_logger.addHandler(handler)
    application_logger.setLevel(logging.INFO)
    application_logger.propagate = False

    logging.getLogger("uvicorn.access").disabled = True


def setup_logging() -> None:
    """保留早期命令行脚本使用的简洁文本日志配置。"""
    logging.basicConfig(
        level=logging.INFO,
        format='%(levelname)s - %(message)s'
    )
