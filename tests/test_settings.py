from copy import deepcopy
from pathlib import Path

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


@pytest.fixture(autouse=True)
def isolate_settings_sources(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """隔离本文件各测试的外部配置，结束后由 monkeypatch 恢复环境与目录。"""
    for field_name, field in AppSettings.model_fields.items():
        monkeypatch.delenv(field_name, raising=False)
        if isinstance(field.validation_alias, str):
            monkeypatch.delenv(field.validation_alias, raising=False)
    # get_settings() 仍走真实配置加载，但不能读取开发者的个人 .env。
    monkeypatch.chdir(tmp_path)


def _build_settings(**overrides: str) -> AppSettings:
    """用显式测试输入构造配置，不读取 dotenv；环境变量由测试自行控制。"""
    values = deepcopy(VALID_SETTINGS_INPUT)
    values.update(overrides)
    return AppSettings(_env_file=None, **values)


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


def test_settings_defaults_do_not_read_dotenv(tmp_path: Path) -> None:
    """即使当前目录存在 dotenv，测试构造入口也应保留代码默认值。"""
    (tmp_path / ".env").write_text(
        "DEEPSEEK_BASE_URL=http://127.0.0.1:2\n"
        "DEEPSEEK_MODEL=model-from-dotenv\n",
        encoding="utf-8",
    )

    settings = _build_settings()

    assert str(settings.deepseek_base_url) == "https://api.deepseek.com/"
    assert settings.deepseek_model == "deepseek-v4-flash"


def test_explicit_environment_still_overrides_defaults(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """关闭 dotenv 不等于关闭环境读取；测试主动设置的环境仍优先于默认值。"""
    monkeypatch.setenv("DEEPSEEK_BASE_URL", "http://127.0.0.1:1")
    monkeypatch.setenv("DEEPSEEK_MODEL", "model-from-environment")

    settings = _build_settings()

    assert str(settings.deepseek_base_url) == "http://127.0.0.1:1/"
    assert settings.deepseek_model == "model-from-environment"


def test_constructor_values_override_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """保留显式构造参数高于环境变量的真实配置优先级。"""
    monkeypatch.setenv("DEEPSEEK_BASE_URL", "http://127.0.0.1:1")
    monkeypatch.setenv("DEEPSEEK_MODEL", "model-from-environment")

    settings = _build_settings(
        deepseek_base_url="http://127.0.0.1:2",
        deepseek_model="model-from-constructor",
    )

    assert str(settings.deepseek_base_url) == "http://127.0.0.1:2/"
    assert settings.deepseek_model == "model-from-constructor"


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
