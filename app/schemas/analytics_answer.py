"""定义智能问数结果解释阶段的输入输出合同。"""

from enum import StrEnum
from typing import Annotated, Literal, Self

from pydantic import AwareDatetime, Field, model_validator

from app.schemas.analytics_query import QueryIntent, StrictContractModel
from app.schemas.analytics_query_execution import (
    AnalyticsQueryExecutionReasonCode,
    AnalyticsQueryResult,
)


class AnalyticsAnswerApplicability(StrEnum):
    """定义指标结果的适用程度。"""

    # 指标适用
    APPLICABLE = "applicable"
    # 部分适用
    PARTIALLY_APPLICABLE = "partially_applicable"
    # 指标不适用
    NOT_APPLICABLE = "not_applicable"


class AnalyticsAnswerFailureReasonCode(StrEnum):
    """定义结果解释阶段的稳定失败原因。"""

    # 查询执行失败
    EXECUTION_FAILED = "execution_failed"
    # 结果结构与指标不匹配
    RESULT_SHAPE_MISMATCH = "result_shape_mismatch"
    # 结果值语义不一致
    RESULT_VALUE_INCONSISTENT = "result_value_inconsistent"


class AnalyticsSafeDataSource(StrEnum):
    """定义允许向回答暴露的数据来源。"""

    # 已发布内容安全分析视图
    PUBLISHED_CONTENTS = "analytics_safe.published_contents"
    # 线索安全分析视图
    LEADS = "analytics_safe.leads"
    # 阶段事件安全分析视图
    LEAD_STAGE_EVENTS = "analytics_safe.lead_stage_events"


class AnalyticsAnswerDataSource(StrictContractModel):
    """描述回答所依据的单个安全数据对象。"""

    safe_object: AnalyticsSafeDataSource
    display_name: str = Field(min_length=1)

    @model_validator(mode="after")
    def validate_after(self) -> Self:
        """拒绝缺少可读名称的数据来源。"""

        if not self.display_name.strip():
            raise ValueError("display_name 不能为空字符串或纯空白")

        return self


class AnalyticsAnswerSucceeded(StrictContractModel):
    """定义已安全形成结果解释的成功合同。"""

    status: Literal["answered"]
    applicability: AnalyticsAnswerApplicability
    request_at: AwareDatetime
    query_intent: QueryIntent
    metric_name: str
    metric_definition: str
    summary: str
    result: AnalyticsQueryResult
    data_sources: tuple[AnalyticsAnswerDataSource, ...] = Field(min_length=1)
    notices: tuple[str, ...] = ()

    @model_validator(mode="after")
    def validate_after(self) -> Self:
        """校验回答文本、提示信息和数据来源的内部约束。"""

        if any(
            not value.strip()
            for value in (
                self.metric_name,
                self.metric_definition,
                self.summary,
            )
        ):
            raise ValueError("metric_name、metric_definition、summary 都不能为空字符串或纯空白")

        normalized_notices = tuple(notice.strip() for notice in self.notices)
        if any(not notice for notice in normalized_notices):
            raise ValueError("notices 不能包含空字符串或纯空白")
        if len(set(normalized_notices)) != len(normalized_notices):
            raise ValueError("notices 不能包含重复内容")

        safe_objects = tuple(
            data_source.safe_object
            for data_source in self.data_sources
        )
        if len(set(safe_objects)) != len(safe_objects):
            raise ValueError("data_sources 不能包含重复的安全数据对象")

        return self


class AnalyticsAnswerFailed(StrictContractModel):
    """定义未能安全形成结果解释的失败合同。"""

    status: Literal["failed"]
    reason_code: AnalyticsAnswerFailureReasonCode
    message: str
    request_at: AwareDatetime
    query_intent: QueryIntent
    execution_reason_code: AnalyticsQueryExecutionReasonCode | None = None

    @model_validator(mode="after")
    def validate_after(self) -> Self:
        """校验失败原因与查询执行原因之间的对应关系。"""

        if not self.message.strip():
            raise ValueError("message 不能为空字符串或纯空白")

        if (
            self.reason_code == AnalyticsAnswerFailureReasonCode.EXECUTION_FAILED
            and self.execution_reason_code is None
        ):
            raise ValueError("reason_code=EXECUTION_FAILED 时，execution_reason_code 必须存在")

        if (
            self.reason_code != AnalyticsAnswerFailureReasonCode.EXECUTION_FAILED
            and self.execution_reason_code is not None
        ):
            raise ValueError("reason_code!=EXECUTION_FAILED 时，execution_reason_code 必须为 None")

        return self


AnalyticsAnswerDecision = Annotated[
    AnalyticsAnswerSucceeded | AnalyticsAnswerFailed,
    Field(discriminator="status"),
]
