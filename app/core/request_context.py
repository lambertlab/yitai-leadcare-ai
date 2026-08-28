import re
from contextvars import ContextVar, Token
from uuid import uuid4

REQUEST_ID_HEADER = "X-Request-ID"
REQUEST_ID_PATTERN = re.compile(
    r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}"
)
_REQUEST_ID_CONTEXT: ContextVar[str | None] = ContextVar(
    "request_id",
    default=None,
)


def resolve_request_id(candidate: str | None) -> str:
    """复用合法入站请求 ID；缺失或非法时生成服务端请求 ID。"""
    if candidate is not None and REQUEST_ID_PATTERN.fullmatch(candidate):
        return candidate
    return uuid4().hex


def bind_request_id(request_id: str) -> Token[str | None]:
    """把请求 ID 绑定到当前执行上下文并返回恢复令牌。"""
    return _REQUEST_ID_CONTEXT.set(request_id)


def get_request_id() -> str | None:
    """读取当前执行上下文中的请求 ID。"""
    return _REQUEST_ID_CONTEXT.get()


def reset_request_id(token: Token[str | None]) -> None:
    """按令牌恢复绑定前的请求 ID，避免上下文污染后续请求。"""
    _REQUEST_ID_CONTEXT.reset(token)
