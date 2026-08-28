import asyncio
from unittest.mock import Mock

import pytest

from app.core import request_context
from app.core.request_context import (
    REQUEST_ID_PATTERN,
    bind_request_id,
    get_request_id,
    reset_request_id,
    resolve_request_id,
)


@pytest.mark.parametrize(
    "candidate",
    (
        "a",
        "web-20260827-001",
        "batch_job.17",
        "A" * 64,
    ),
)
def test_resolve_request_id_reuses_valid_candidate(candidate: str) -> None:
    assert resolve_request_id(candidate) == candidate


@pytest.mark.parametrize(
    "candidate",
    (
        None,
        "",
        " bad",
        "bad ",
        "bad/value",
        "中文",
        "A" * 65,
        "valid-prefix\nforged-log",
    ),
)
def test_resolve_request_id_replaces_missing_or_invalid_candidate(
    monkeypatch: pytest.MonkeyPatch,
    candidate: str | None,
) -> None:
    generated_id = "0123456789abcdef0123456789abcdef"
    monkeypatch.setattr(
        request_context,
        "uuid4",
        Mock(return_value=Mock(hex=generated_id)),
    )

    assert resolve_request_id(candidate) == generated_id
    assert REQUEST_ID_PATTERN.fullmatch(generated_id)


def test_request_id_token_restores_previous_context() -> None:
    assert get_request_id() is None

    outer_token = bind_request_id("request-a")
    try:
        assert get_request_id() == "request-a"
        inner_token = bind_request_id("request-b")
        try:
            assert get_request_id() == "request-b"
        finally:
            reset_request_id(inner_token)
        assert get_request_id() == "request-a"
    finally:
        reset_request_id(outer_token)

    assert get_request_id() is None


def test_concurrent_tasks_keep_request_ids_isolated() -> None:
    async def observe_request_id(request_id: str) -> str | None:
        token = bind_request_id(request_id)
        try:
            await asyncio.sleep(0)
            return get_request_id()
        finally:
            reset_request_id(token)

    async def run_scenario() -> tuple[str | None, str | None]:
        first, second = await asyncio.gather(
            observe_request_id("request-a"),
            observe_request_id("request-b"),
        )
        return first, second

    assert asyncio.run(run_scenario()) == ("request-a", "request-b")
    assert get_request_id() is None
