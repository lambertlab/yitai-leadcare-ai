import asyncio
from unittest.mock import Mock

import pytest
from fastapi import FastAPI

from app.core import runtime as runtime_module
from app.core.runtime import (
    AppRuntime,
    app_lifespan,
    close_app_runtime,
    create_app_runtime,
)
from app.core.model_reliability import ModelRetryPolicy
from app.core.settings import AppSettings


def _build_settings() -> AppSettings:
    return AppSettings(
        database_url="postgresql+psycopg://app_user:fake-password@db/yitai",
        analytics_reader_database_url=(
            "postgresql+psycopg://"
            "yitai_analytics_reader:fake-reader-password@db/yitai"
        ),
        deepseek_api_key="fake-deepseek-key",
    )


def _build_runtime() -> AppRuntime:
    return AppRuntime(
        settings=_build_settings(),
        primary_engine=Mock(),
        primary_session_factory=Mock(),
        analytics_reader_engine=Mock(),
        analytics_reader_session_factory=Mock(),
        deepseek_client=Mock(),
        model_retry_policy=ModelRetryPolicy(),
    )


def test_create_app_runtime_binds_process_scoped_resources_without_external_calls(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = _build_settings()
    primary_engine = Mock()
    reader_engine = Mock()
    primary_session_factory = Mock()
    reader_session_factory = Mock()
    deepseek_client = Mock()
    create_engine_mock = Mock(side_effect=[primary_engine, reader_engine])
    sessionmaker_mock = Mock(
        side_effect=[primary_session_factory, reader_session_factory]
    )
    openai_mock = Mock(return_value=deepseek_client)
    monkeypatch.setattr(runtime_module, "create_engine", create_engine_mock)
    monkeypatch.setattr(runtime_module, "sessionmaker", sessionmaker_mock)
    monkeypatch.setattr(runtime_module, "OpenAI", openai_mock)

    runtime = create_app_runtime(settings)

    assert runtime.settings is settings
    assert runtime.primary_engine is primary_engine
    assert runtime.primary_session_factory is primary_session_factory
    assert runtime.analytics_reader_engine is reader_engine
    assert runtime.analytics_reader_session_factory is reader_session_factory
    assert runtime.deepseek_client is deepseek_client
    assert create_engine_mock.call_args_list[0].args == (
        settings.database_url.get_secret_value(),
    )
    assert create_engine_mock.call_args_list[1].args == (
        settings.analytics_reader_database_url.get_secret_value(),
    )
    sessionmaker_mock.assert_any_call(
        bind=primary_engine,
        autoflush=False,
        autocommit=False,
    )
    sessionmaker_mock.assert_any_call(
        bind=reader_engine,
        autoflush=False,
        autocommit=False,
    )
    openai_call = openai_mock.call_args
    assert openai_call.kwargs["api_key"] == (
        settings.deepseek_api_key.get_secret_value()
    )
    assert openai_call.kwargs["base_url"] == str(settings.deepseek_base_url)
    assert openai_call.kwargs["max_retries"] == 0
    timeout = openai_call.kwargs["timeout"]
    assert timeout.connect == settings.deepseek_connect_timeout_seconds
    assert timeout.read == settings.deepseek_read_timeout_seconds
    assert timeout.write == settings.deepseek_write_timeout_seconds
    assert timeout.pool == settings.deepseek_pool_timeout_seconds
    assert runtime.model_retry_policy == ModelRetryPolicy(
        max_attempts=settings.deepseek_max_attempts,
        base_delay_seconds=settings.deepseek_retry_base_delay_seconds,
        max_delay_seconds=settings.deepseek_retry_max_delay_seconds,
    )
    primary_engine.dispose.assert_not_called()
    reader_engine.dispose.assert_not_called()
    deepseek_client.close.assert_not_called()


def test_create_app_runtime_cleans_created_engines_if_client_creation_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    primary_engine = Mock()
    reader_engine = Mock()
    monkeypatch.setattr(
        runtime_module,
        "create_engine",
        Mock(side_effect=[primary_engine, reader_engine]),
    )
    monkeypatch.setattr(runtime_module, "sessionmaker", Mock())
    monkeypatch.setattr(
        runtime_module,
        "OpenAI",
        Mock(side_effect=RuntimeError("client creation failed")),
    )

    with pytest.raises(RuntimeError, match="client creation failed"):
        create_app_runtime(_build_settings())

    reader_engine.dispose.assert_called_once_with()
    primary_engine.dispose.assert_called_once_with()


def test_close_app_runtime_continues_cleanup_after_one_resource_fails() -> None:
    runtime = _build_runtime()
    runtime.deepseek_client.close.side_effect = RuntimeError("client close failed")

    with pytest.raises(RuntimeError, match="client close failed"):
        close_app_runtime(runtime)

    runtime.deepseek_client.close.assert_called_once_with()
    runtime.analytics_reader_engine.dispose.assert_called_once_with()
    runtime.primary_engine.dispose.assert_called_once_with()


def test_app_lifespan_publishes_then_removes_runtime_state(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = FastAPI()
    settings = _build_settings()
    runtime = _build_runtime()
    close_mock = Mock()
    monkeypatch.setattr(runtime_module, "get_settings", Mock(return_value=settings))
    monkeypatch.setattr(
        runtime_module,
        "create_app_runtime",
        Mock(return_value=runtime),
    )
    monkeypatch.setattr(runtime_module, "close_app_runtime", close_mock)

    async def run_lifespan() -> None:
        async with app_lifespan(app):
            assert app.state.runtime is runtime
        assert not hasattr(app.state, "runtime")

    asyncio.run(run_lifespan())

    close_mock.assert_called_once_with(runtime)


def test_app_lifespan_removes_runtime_state_even_if_cleanup_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = FastAPI()
    runtime = _build_runtime()
    monkeypatch.setattr(runtime_module, "get_settings", Mock(return_value=runtime.settings))
    monkeypatch.setattr(
        runtime_module,
        "create_app_runtime",
        Mock(return_value=runtime),
    )
    monkeypatch.setattr(
        runtime_module,
        "close_app_runtime",
        Mock(side_effect=RuntimeError("runtime close failed")),
    )

    async def run_lifespan() -> None:
        async with app_lifespan(app):
            assert app.state.runtime is runtime

    with pytest.raises(RuntimeError, match="runtime close failed"):
        asyncio.run(run_lifespan())

    assert not hasattr(app.state, "runtime")
