from enum import StrEnum
from typing import Annotated, Literal

from pydantic import Field

from app.schemas.analytics_query import StrictContractModel


class ValidatedSqlQuery(StrictContractModel):
    """保存通过 U7 全部规则校验且未经改写的原始 SQL。"""

    # 实际完成校验的原始 SQL
    sql: str = Field(min_length=1)


class SqlValidationAccepted(StrictContractModel):
    """表示 SQL 候选通过查询前安全校验。"""

    status: Literal["accepted"]
    query: ValidatedSqlQuery


class SqlValidationReasonCode(StrEnum):
    """定义 SQL 查询前校验的稳定拒绝原因。"""

    # SQL 内容为空
    EMPTY_SQL = "empty_sql"
    # SQL 解析失败
    PARSE_ERROR = "parse_error"
    # 包含多条语句
    MULTIPLE_STATEMENTS = "multiple_statements"
    # 包含非只读语句
    NON_READ_ONLY_STATEMENT = "non_read_only_statement"
    # 查询结构超出第一版范围
    UNSUPPORTED_QUERY_SHAPE = "unsupported_query_shape"
    # 使用了未授权数据对象
    DISALLOWED_OBJECT = "disallowed_object"
    # 使用了未授权或无法解析的字段
    DISALLOWED_COLUMN = "disallowed_column"
    # 使用通配符返回字段
    WILDCARD_PROJECTION = "wildcard_projection"
    # 使用未授权函数
    DISALLOWED_FUNCTION = "disallowed_function"


class SqlValidationRejected(StrictContractModel):
    """表示 SQL 候选被某一个固定优先级规则拒绝。"""

    status: Literal["rejected"]
    reason_code: SqlValidationReasonCode


SqlValidationDecision = Annotated[
    SqlValidationAccepted | SqlValidationRejected,
    Field(discriminator="status"),
]
