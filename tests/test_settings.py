from copy import deepcopy

import pytest
from pydantic import ValidationError

from app.core.settings import AppSettings, get_settings


VALID_SETTINGS_INPUT = {
    "database_url": "postgresql+psycopg://app_user:fake-password@db/yitai",
    "analytics_reader_database_url": (
        "postgresql+psycopg://yitai_analytics_reader:fake-reader-password@db/yitai"
    ),
    "deepseek_api_key": "fake-deepseek-key",
}


def _build_settings(**overrides: str) -> AppSettings:
    values = deepcopy(VALID_SETTINGS_INPUT)
    values.update(overrides)
    return AppSettings(**values)


def test_valid_settings_apply_defaults_and_keep_secrets_masked() -> None:
    settings = _build_settings()

    assert str(settings.deepseek_base_url) == "https://api.deepseek.com/"
    assert settings.deepseek_model == "deepseek-v4-flash"
    assert settings.deepseek_connect_timeout_seconds == 5
    assert settings.deepseek_read_timeout_seconds == 30
    assert settings.deepseek_write_timeout_seconds == 10
    assert settings.deepseek_pool_timeout_seconds == 5
    assert settings.deepseek_max_attempts == 2
    assert settings.deepseek_retry_base_delay_seconds == 0.5
    assert settings.deepseek_retry_max_delay_seconds == 5
    assert str(settings.database_url) == "**********"
    assert settings.database_url.get_secret_value() == VALID_SETTINGS_INPUT["database_url"]


@pytest.mark.parametrize(
    ("overrides", "expected_message"),
    [
        (
            {"database_url": "postgresql://app_user:fake-password@db/yitai"},
            "postgresql+psycopg",
        ),
        (
            {
                "analytics_reader_database_url": (
                    "postgresql+psycopg://wrong_reader:fake-password@db/yitai"
                )
            },
            "yitai_analytics_reader",
        ),
        ({"deepseek_api_key": "   "}, "DEEPSEEK_API_KEY 不能为空"),
        (
            {"deepseek_api_key": "  your_deepseek_api_key_here  "},
            "不能使用示例占位值",
        ),
        ({"deepseek_model": "   "}, "模型名去除首尾空白后不能为空"),
        (
            {"deepseek_connect_timeout_seconds": "0"},
            "deepseek_connect_timeout_seconds",
        ),
        (
            {"deepseek_max_attempts": "3"},
            "deepseek_max_attempts",
        ),
        (
            {
                "deepseek_retry_base_delay_seconds": "2",
                "deepseek_retry_max_delay_seconds": "1",
            },
            "不能小于基础退避",
        ),
        (
            {
                "analytics_reader_database_url": (
                    "postgresql+psycopg://yitai_analytics_reader:fake-password@db/other"
                )
            },
            "两个数据库 URL 指向的数据库名必须相同",
        ),
    ],
)
def test_invalid_settings_fail_without_exposing_input(
    overrides: dict[str, str],
    expected_message: str,
) -> None:
    with pytest.raises(ValidationError) as captured:
        _build_settings(**overrides)

    error_message = str(captured.value)
    assert expected_message in error_message
    assert "fake-password" not in error_message
    assert "fake-reader-password" not in error_message


def test_settings_are_immutable() -> None:
    settings = _build_settings()

    with pytest.raises(ValidationError):
        settings.deepseek_model = "another-model"


def test_get_settings_reads_environment_once_until_cache_is_cleared(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DATABASE_URL", VALID_SETTINGS_INPUT["database_url"])
    monkeypatch.setenv(
        "ANALYTICS_READER_DATABASE_URL",
        VALID_SETTINGS_INPUT["analytics_reader_database_url"],
    )
    monkeypatch.setenv("DEEPSEEK_API_KEY", VALID_SETTINGS_INPUT["deepseek_api_key"])
    monkeypatch.setenv("DEEPSEEK_MODEL", "model-before-change")
    get_settings.cache_clear()

    try:
        first = get_settings()
        monkeypatch.setenv("DEEPSEEK_MODEL", "model-after-change")
        cached = get_settings()

        assert cached is first
        assert cached.deepseek_model == "model-before-change"

        get_settings.cache_clear()
        refreshed = get_settings()

        assert refreshed is not first
        assert refreshed.deepseek_model == "model-after-change"
    finally:
        get_settings.cache_clear()
