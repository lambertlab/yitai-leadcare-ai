from enum import StrEnum
from typing import Annotated, Literal, Self

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator


class StrictContractModel(BaseModel):
    """禁止接收合同之外额外字段的严格数据模型基类"""
    model_config = ConfigDict(extra="forbid")


class Metric(StrEnum):
    """指标"""
    # 新增线索数
    NEW_LEAD_COUNT = "new_lead_count"
    # 当前阶段分布
    CURRENT_STAGE_DISTRIBUTION = "current_stage_distribution"
    # 专业复核数量与比例
    PROFESSIONAL_FOLLOW_UP_SUMMARY = "professional_follow_up_summary"
    # 加企微转化率
    WECHAT_ADDED_CONVERSION_RATE = "wechat_added_conversion_rate"
    # 深度咨询转化率
    DEEP_CONSULTATION_CONVERSION_RATE = "deep_consultation_conversion_rate"
    # 首次阶段推进用时
    FIRST_STAGE_REACH_DURATION = "first_stage_reach_duration"


class TargetStage(StrEnum):
    """目标阶段"""
    # 已加企微
    WECHAT_ADDED = "wechat_added"
    # 深度咨询
    DEEP_CONSULTATION = "deep_consultation"


class SourcePlatform(StrEnum):
    """来源平台"""
    # 小红书
    XIAOHONGSHU = "xiaohongshu"
    # 抖音
    DOUYIN = "douyin"


class GroupByDimension(StrEnum):
    """分组维度"""
    # 来源平台
    SOURCE_PLATFORM = "source_platform"
    # 来源内容
    SOURCE_CONTENT = "source_content"


class SortDirection(StrEnum):
    """排序方向"""
    # 升序，例如推进用时最短优先
    ASC = "asc"
    # 降序，例如转化率最高优先
    DESC = "desc"


class ClarifyReasonCode(StrEnum):
    """澄清原因编码"""
    # 缺少指标
    MISSING_METRIC = "missing_metric"
    # 指标有歧义
    AMBIGUOUS_METRIC = "ambiguous_metric"
    # 缺少批次时间范围
    MISSING_TIME_RANGE = "missing_time_range"
    # 时间范围有歧义
    AMBIGUOUS_TIME_RANGE = "ambiguous_time_range"
    # 缺少目标阶段
    MISSING_TARGET_STAGE = "missing_target_stage"
    # 排名依据有歧义
    AMBIGUOUS_RANKING_CRITERION = "ambiguous_ranking_criterion"
    # 缺少排名数量
    MISSING_RANKING_LIMIT = "missing_ranking_limit"
    # 缺少分组对象
    MISSING_GROUP_DIMENSION = "missing_group_dimension"


class ClarificationField(StrEnum):
    """待澄清字段编码"""
    # 指标
    METRIC = "metric"
    # 线索批次时间范围
    COHORT_TIME_RANGE = "cohort_time_range"
    # 目标阶段
    TARGET_STAGE = "target_stage"
    # 分组维度
    GROUP_BY = "group_by"
    # 排名依据
    RANKING_CRITERION = "ranking_criterion"
    # 排名数量
    RANKING_LIMIT = "ranking_limit"


class RefuseReasonCode(StrEnum):
    """拒绝原因编码"""
    # 请求敏感明细
    SENSITIVE_DETAIL_REQUEST = "sensitive_detail_request"
    # 请求医疗判断
    MEDICAL_JUDGMENT_REQUEST = "medical_judgment_request"
    # 请求写操作
    WRITE_OPERATION_REQUEST = "write_operation_request"
    # 指标未定义
    UNSUPPORTED_METRIC = "unsupported_metric"
    # 当前数据不支持
    UNSUPPORTED_DATA_REQUEST = "unsupported_data_request"
    # 问题不属于当前能力范围
    UNSUPPORTED_QUESTION = "unsupported_question"


class QueryFilters(StrictContractModel):
    """查询过滤条件"""
    source_platform: SourcePlatform | None = None


class RankingSpec(StrictContractModel):
    """排名规则"""
    direction: SortDirection
    limit: int = Field(ge=1, le=10)


class QueryIntent(StrictContractModel):
    """结构化查询意图"""
    metric: Metric
    cohort_start_at: AwareDatetime
    cohort_end_at: AwareDatetime
    observation_end_at: AwareDatetime | None = None
    target_stage: TargetStage | None = None
    filters: QueryFilters | None = None
    group_by: GroupByDimension | None = None
    ranking: RankingSpec | None = None

    @model_validator(mode="after")
    def validate_field_combinations(self) -> Self:
        """校验结构化查询意图中的跨字段业务约束。"""
        # 批次时间
        if self.cohort_start_at >= self.cohort_end_at:
            raise ValueError("批次开始时间必须早于批次结束时间")

        # 目标阶段
        if (
            self.metric == Metric.FIRST_STAGE_REACH_DURATION
            and self.target_stage is None
        ):
            raise ValueError("首次阶段推进用时必须指定目标阶段")
        if (
            self.metric != Metric.FIRST_STAGE_REACH_DURATION
            and self.target_stage is not None
        ):
            raise ValueError("当前指标不允许设置目标阶段")

        # 观察截止时点
        if self.observation_end_at is not None and self.metric not in (
            Metric.WECHAT_ADDED_CONVERSION_RATE,
            Metric.DEEP_CONSULTATION_CONVERSION_RATE,
            Metric.FIRST_STAGE_REACH_DURATION,
        ):
            raise ValueError("当前指标不允许设置观察截止时点")

        if (
            self.observation_end_at is not None
            and self.observation_end_at < self.cohort_end_at
        ):
            raise ValueError("观察截止时点不得早于批次结束时间")

        # 排名与分组
        if self.ranking is not None and self.group_by is None:
            raise ValueError("排名必须指定分组维度")

        # 禁止存在歧义的排名
        if self.metric in (
            Metric.CURRENT_STAGE_DISTRIBUTION,
            Metric.PROFESSIONAL_FOLLOW_UP_SUMMARY,
        ) and self.ranking is not None:
            raise ValueError("当前指标有多个候选排序值，第一版不支持排名")

        return self


class QueryDecision(StrictContractModel):
    """允许进入查询链路"""
    route: Literal["query"]
    intent: QueryIntent


class ClarifyDecision(StrictContractModel):
    """要求用户澄清"""
    route: Literal["clarify"]
    reason_code: ClarifyReasonCode
    clarification_fields: list[ClarificationField] = Field(min_length=1)


class RefuseDecision(StrictContractModel):
    """拒绝请求"""
    route: Literal["refuse"]
    reason_code: RefuseReasonCode


RouteDecision = Annotated[
    QueryDecision | ClarifyDecision | RefuseDecision,
    Field(discriminator="route"),
]
