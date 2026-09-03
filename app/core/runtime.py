from collections.abc import AsyncIterator
from contextlib import ExitStack, asynccontextmanager
from dataclasses import dataclass

import httpx
from fastapi import FastAPI
from openai import OpenAI
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.logging_config import setup_application_logging
from app.core.model_reliability import ModelRetryPolicy
from app.core.settings import AppSettings, get_settings


@dataclass(frozen=True)
class AppRuntime:
    settings: AppSettings
    primary_engine: Engine
    primary_session_factory: sessionmaker[Session]
    analytics_reader_engine: Engine
    analytics_reader_session_factory: sessionmaker[Session]
    deepseek_client: OpenAI
    model_retry_policy: ModelRetryPolicy


def create_app_runtime(settings: AppSettings) -> AppRuntime:
    """资源创建"""
    with ExitStack() as cleanup:
        database_url = settings.database_url.get_secret_value()
        primary_engine = create_engine(database_url)
        cleanup.callback(primary_engine.dispose)
        primary_session_factory = sessionmaker(
            bind=primary_engine,
            autoflush=False,
            autocommit=False,
        )

        analytics_reader_database_url = settings.analytics_reader_database_url.get_secret_value()
        analytics_reader_engine = create_engine(analytics_reader_database_url)
        cleanup.callback(analytics_reader_engine.dispose)
        analytics_reader_session_factory = sessionmaker(
            bind=analytics_reader_engine,
            autoflush=False,
            autocommit=False,
        )

        deepseek_api_key = settings.deepseek_api_key.get_secret_value()
        deepseek_base_url = str(settings.deepseek_base_url)
        deepseek_timeout = httpx.Timeout(
            connect=settings.deepseek_connect_timeout_seconds,
            read=settings.deepseek_read_timeout_seconds,
            write=settings.deepseek_write_timeout_seconds,
            pool=settings.deepseek_pool_timeout_seconds,
        )
        deepseek_client = OpenAI(
            api_key=deepseek_api_key,
            base_url=deepseek_base_url,
            timeout=deepseek_timeout,
            max_retries=0,
        )
        cleanup.callback(deepseek_client.close)
        model_retry_policy = ModelRetryPolicy(
            max_attempts=settings.deepseek_max_attempts,
            base_delay_seconds=(
                settings.deepseek_retry_base_delay_seconds
            ),
            max_delay_seconds=settings.deepseek_retry_max_delay_seconds,
        )

        runtime = AppRuntime(
            settings=settings,
            primary_engine=primary_engine,
            primary_session_factory=primary_session_factory,
            analytics_reader_engine=analytics_reader_engine,
            analytics_reader_session_factory=analytics_reader_session_factory,
            deepseek_client=deepseek_client,
            model_retry_policy=model_retry_policy,
        )
        cleanup.pop_all()
        return runtime


def close_app_runtime(runtime: AppRuntime) -> None:
    """资源关闭"""
    with ExitStack() as cleanup:
        cleanup.callback(runtime.primary_engine.dispose)
        cleanup.callback(runtime.analytics_reader_engine.dispose)
        cleanup.callback(runtime.deepseek_client.close)


@asynccontextmanager
async def app_lifespan(app: FastAPI) -> AsyncIterator[None]:
    setup_application_logging()
    settings = get_settings()
    runtime = create_app_runtime(settings)
    app.state.runtime = runtime

    try:
        yield
    finally:
        try:
            close_app_runtime(runtime)
        finally:
            del app.state.runtime
