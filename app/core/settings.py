from functools import lru_cache
from typing import Self

from pydantic import (
    AnyHttpUrl,
    Field,
    SecretStr,
    field_validator,
    model_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError


class AppSettings(BaseSettings):
    database_url: SecretStr = Field(validation_alias="DATABASE_URL")
    analytics_reader_database_url: SecretStr = Field(validation_alias="ANALYTICS_READER_DATABASE_URL")
    deepseek_api_key: SecretStr = Field(validation_alias="DEEPSEEK_API_KEY")
    deepseek_base_url: AnyHttpUrl = Field(
        default=AnyHttpUrl("https://api.deepseek.com"),
        validation_alias="DEEPSEEK_BASE_URL",
    )
    deepseek_model: str = Field(
        default="deepseek-v4-flash",
        validation_alias="DEEPSEEK_MODEL",
    )
    deepseek_connect_timeout_seconds: float = Field(
        default=5.0,
        gt=0,
        validation_alias="DEEPSEEK_CONNECT_TIMEOUT_SECONDS",
    )
    deepseek_read_timeout_seconds: float = Field(
        default=30.0,
        gt=0,
        validation_alias="DEEPSEEK_READ_TIMEOUT_SECONDS",
    )
    deepseek_write_timeout_seconds: float = Field(
        default=10.0,
        gt=0,
        validation_alias="DEEPSEEK_WRITE_TIMEOUT_SECONDS",
    )
    deepseek_pool_timeout_seconds: float = Field(
        default=5.0,
        gt=0,
        validation_alias="DEEPSEEK_POOL_TIMEOUT_SECONDS",
    )
    deepseek_max_attempts: int = Field(
        default=2,
        ge=1,
        le=2,
        validation_alias="DEEPSEEK_MAX_ATTEMPTS",
    )
    deepseek_retry_base_delay_seconds: float = Field(
        default=0.5,
        ge=0,
        validation_alias="DEEPSEEK_RETRY_BASE_DELAY_SECONDS",
    )
    deepseek_retry_max_delay_seconds: float = Field(
        default=5.0,
        ge=0,
        validation_alias="DEEPSEEK_RETRY_MAX_DELAY_SECONDS",
    )

    model_config = SettingsConfigDict(
        # 从仓库根目录 .env 读取
        env_file=".env",
        # 配置文件编码 UTF-8
        env_file_encoding="utf-8",
        # 环境变量名区分大小写
        case_sensitive=True,
        # 测试可以使用 Python 字段名直接构造
        populate_by_name=True,
        # 忽略 .env 中不属于本对象的额外字段
        extra="ignore",
        # 配置对象不可修改
        frozen=True,
        # 校验错误隐藏输入值，降低密钥泄露风险
        hide_input_in_errors=True,
    )

    @field_validator("database_url")
    @classmethod
    def database_url_validator(cls, database_url: SecretStr) -> SecretStr:
        try:
            url = make_url(database_url.get_secret_value())
        except ArgumentError as error:
            raise ValueError("DATABASE_URL 格式不合法") from error
        if url.drivername != "postgresql+psycopg":
            raise ValueError("database_url 的驱动必须是 postgresql+psycopg")
        if not url.username:
            raise ValueError("database_url 缺失 username")
        if not url.password:
            raise ValueError("database_url 缺失 password")
        if not url.database:
            raise ValueError("database_url 缺失 database")
        return database_url

    @field_validator("analytics_reader_database_url")
    @classmethod
    def analytics_reader_database_url_validator(cls, analytics_reader_database_url: SecretStr) -> SecretStr:
        try:
            url = make_url(analytics_reader_database_url.get_secret_value())
        except ArgumentError as error:
            raise ValueError("ANALYTICS_READER_DATABASE_URL 格式不合法") from error
        if url.drivername != "postgresql+psycopg":
            raise ValueError("analytics_reader_database_url 的驱动必须是 postgresql+psycopg")
        if url.username != "yitai_analytics_reader":
            raise ValueError("ANALYTICS_READER_DATABASE_URL 的 username 必须使用 yitai_analytics_reader")
        if not url.password:
            raise ValueError("analytics_reader_database_url 缺失 password")
        if not url.database:
            raise ValueError("analytics_reader_database_url 缺失 database")
        return analytics_reader_database_url

    @field_validator("deepseek_api_key")
    @classmethod
    def deepseek_api_key_validator(cls, deepseek_api_key: SecretStr) -> SecretStr:
        value = deepseek_api_key.get_secret_value().strip()
        if not value:
            raise ValueError("DEEPSEEK_API_KEY 不能为空")
        if value == "your_deepseek_api_key_here":
            raise ValueError("DEEPSEEK_API_KEY 不能使用示例占位值")
        return SecretStr(value)

    @field_validator("deepseek_model")
    @classmethod
    def deepseek_model_validator(cls, deepseek_model: str) -> str:
        value = deepseek_model.strip()
        if not value:
            raise ValueError("模型名去除首尾空白后不能为空")
        return value

    @model_validator(mode="after")
    def validate_settings(self) -> Self:
        database_url = make_url(self.database_url.get_secret_value())
        analytics_reader_database_url = make_url(self.analytics_reader_database_url.get_secret_value())
        if database_url.database != analytics_reader_database_url.database:
            raise ValueError("两个数据库 URL 指向的数据库名必须相同")
        if (
            self.deepseek_retry_max_delay_seconds
            < self.deepseek_retry_base_delay_seconds
        ):
            raise ValueError(
                "DEEPSEEK_RETRY_MAX_DELAY_SECONDS 不能小于基础退避"
            )
        return self


@lru_cache
def get_settings() -> AppSettings:
    return AppSettings()
