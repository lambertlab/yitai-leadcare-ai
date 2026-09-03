"""提供请求关联、计时和安全结构化完成日志中间件。"""

import logging
from time import perf_counter

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.logging_config import REQUEST_LOGGER_NAME
from app.core.model_observability import (
    bind_model_request_usage,
    get_model_request_usage_summary,
    reset_model_request_usage,
)
from app.core.request_context import (
    REQUEST_ID_HEADER,
    bind_request_id,
    reset_request_id,
    resolve_request_id,
)


REQUEST_COMPLETED_EVENT = "request_completed"
REQUEST_VALIDATION_FAILURE = "request_validation_failed"
SERVICE_UNAVAILABLE_FAILURE = "service_unavailable"
UNHANDLED_EXCEPTION_FAILURE = "unhandled_exception"

request_logger = logging.getLogger(REQUEST_LOGGER_NAME)


class RequestLoggingMiddleware:
    """为每次 HTTP 请求绑定关联 ID 并记录一条安全完成日志。"""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(
        self,
        scope: Scope,
        receive: Receive,
        send: Send,
    ) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        incoming_request_id = Headers(scope=scope).get(REQUEST_ID_HEADER)
        request_id = resolve_request_id(incoming_request_id)
        request_id_token = bind_request_id(request_id)
        model_usage_token = bind_model_request_usage()
        started_at = perf_counter()
        status_code: int | None = None
        response_started = False
        business_status: str | None = None
        failure_reason_code: str | None = None
        exception_type: str | None = None

        async def send_with_request_id(message: Message) -> None:
            nonlocal response_started, status_code
            if message["type"] == "http.response.start":
                response_started = True
                status_code = message["status"]
                MutableHeaders(scope=message)[REQUEST_ID_HEADER] = request_id
            await send(message)

        try:
            try:
                await self.app(scope, receive, send_with_request_id)
            except Exception as error:
                failure_reason_code = UNHANDLED_EXCEPTION_FAILURE
                exception_type = type(error).__name__
                if response_started:
                    raise
                error_response = JSONResponse(
                    status_code=500,
                    content={"detail": "服务内部错误"},
                )
                await error_response(scope, receive, send_with_request_id)
        finally:
            final_status_code = status_code or 500
            request_state = scope.get("state")
            if isinstance(request_state, dict):
                state_business_status = request_state.get("business_status")
                state_failure_reason = request_state.get(
                    "failure_reason_code"
                )
                if (
                    exception_type is None
                    and isinstance(state_business_status, str)
                ):
                    business_status = state_business_status
                if (
                    failure_reason_code is None
                    and isinstance(state_failure_reason, str)
                ):
                    failure_reason_code = state_failure_reason

            if (
                failure_reason_code is None
                and final_status_code == 422
            ):
                failure_reason_code = REQUEST_VALIDATION_FAILURE
            elif (
                failure_reason_code is None
                and final_status_code == 503
            ):
                failure_reason_code = SERVICE_UNAVAILABLE_FAILURE

            log_fields: dict[str, object] = {
                "event": REQUEST_COMPLETED_EVENT,
                "request_id": request_id,
                "http_method": scope["method"],
                "http_status": final_status_code,
                "duration_ms": round(
                    (perf_counter() - started_at) * 1000,
                    2,
                ),
            }
            model_usage = get_model_request_usage_summary()
            log_fields.update(
                {
                    "model_call_count": model_usage.model_call_count,
                    "model_attempt_count": model_usage.model_attempt_count,
                    "model_retry_count": model_usage.model_retry_count,
                    "model_usage_complete": (
                        model_usage.model_usage_complete
                    ),
                    "cost_estimate_complete": (
                        model_usage.cost_estimate_complete
                    ),
                }
            )
            if model_usage.input_tokens is not None:
                log_fields["gen_ai.usage.input_tokens"] = (
                    model_usage.input_tokens
                )
                log_fields["gen_ai.usage.output_tokens"] = (
                    model_usage.output_tokens
                )
                log_fields["gen_ai.usage.total_tokens"] = (
                    model_usage.total_tokens
                )
            if model_usage.estimated_cost_cny is not None:
                log_fields["estimated_cost_cny"] = (
                    model_usage.estimated_cost_cny
                )
            route_path = getattr(scope.get("route"), "path", None)
            if route_path is not None:
                log_fields["http_route"] = route_path
            if business_status is not None:
                log_fields["business_status"] = business_status
            if failure_reason_code is not None:
                log_fields["failure_reason_code"] = failure_reason_code
            if exception_type is not None:
                log_fields["exception_type"] = exception_type

            if exception_type is not None:
                log_level = logging.ERROR
            elif final_status_code >= 500:
                log_level = logging.WARNING
            else:
                log_level = logging.INFO
            try:
                request_logger.log(
                    log_level,
                    REQUEST_COMPLETED_EVENT,
                    extra=log_fields,
                )
            finally:
                try:
                    reset_model_request_usage(model_usage_token)
                finally:
                    reset_request_id(request_id_token)
