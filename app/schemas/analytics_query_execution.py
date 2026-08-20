from datetime import timedelta
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Literal, Self

from pydantic import AwareDatetime, ConfigDict, Field, model_validator

from app.schemas.analytics_query import StrictContractModel

# 结果值类型
type AnalyticsResultValue = (
    str
    | int
    | float
    | bool
    | Decimal
    | AwareDatetime
    | timedelta
    | None
)


class AnalyticsQueryExecutionReasonCode(StrEnum):
    """定义受限查询执行阶段的稳定失败原因。"""

    # 执行上下文不安全
    UNSAFE_EXECUTION_CONTEXT = "unsafe_execution_context"
    # 查询执行超时
    QUERY_TIMEOUT = "query_timeout"
    # 查询结果超出限制
    RESULT_TOO_LARGE = "result_too_large"
    # 查询结果结构无效
    INVALID_RESULT_SHAPE = "invalid_result_shape"
    # 分析数据库不可用
    DATABASE_UNAVAILABLE = "database_unavailable"
    # 数据库执行失败
    DATABASE_EXECUTION_ERROR = "database_execution_error"


class AnalyticsQueryResult(StrictContractModel):
    """查询结果结构"""

    model_config = ConfigDict(strict=True)

    columns: tuple[str, ...] = Field(min_length=1, max_length=20)
    rows: tuple[dict[str, AnalyticsResultValue], ...] = Field(max_length=100)
    row_count: int = Field(ge=0, le=100)

    @model_validator(mode="after")
    def validate_analytics_query_result(self) -> Self:
        if any(not column.strip() for column in self.columns):
            raise ValueError("列名不能是空字符串或纯空白")
        if len(set(self.columns)) != len(self.columns):
            raise ValueError("列名不能重复")
        if self.row_count != len(self.rows):
            raise ValueError("row_count 必须等于 rows 的实际行数")
        if any(set(row.keys()) != set(self.columns) for row in self.rows):
            raise ValueError("每一行字典的 key 集合必须和 columns 完全一致")
        return self


class AnalyticsQueryExecutionSucceeded(StrictContractModel):
    """成功结果"""

    status: Literal["succeeded"]
    result: AnalyticsQueryResult


class AnalyticsQueryExecutionFailed(StrictContractModel):
    """失败结果"""

    status: Literal["failed"]
    reason_code: AnalyticsQueryExecutionReasonCode


# 成功与失败合同
AnalyticsQueryExecutionDecision = Annotated[
    AnalyticsQueryExecutionSucceeded | AnalyticsQueryExecutionFailed,
    Field(discriminator="status"),
]
