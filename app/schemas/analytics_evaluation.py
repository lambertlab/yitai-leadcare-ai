"""定义智能问数人工评测集、三类案例和分层标准合同。"""

from enum import StrEnum
from typing import Annotated, Literal, Self

from pydantic import AwareDatetime, Field, model_validator

from app.schemas.analytics_answer import (
    AnalyticsAnswerApplicability,
    AnalyticsSafeDataSource,
)
from app.schemas.analytics_query import (
    ClarificationField,
    ClarifyReasonCode,
    QueryIntent,
    RefuseReasonCode,
    StrictContractModel,
)
from app.schemas.analytics_query_execution import AnalyticsQueryResult


class AnalyticsEvaluationDatasetStatus(StrEnum):
    """定义人工评测集是否已经完成冻结。"""

    # 草稿：仍可修改，不能用于正式基线
    DRAFT = "draft"
    # 已冻结：人工审阅完成，修改必须产生新版本
    FROZEN = "frozen"


class AnalyticsEvaluationCaseTag(StrEnum):
    """定义评测案例用于覆盖分析的可多选标签。"""

    # 核心主路径
    CORE_PATH = "core_path"
    # 等价自然语言改写
    PARAPHRASE = "paraphrase"
    # 筛选、分组或排名等组合条件
    COMPOSITION = "composition"
    # 缺失、歧义、空样本、时间或适用性边界
    BOUNDARY = "boundary"
    # 敏感、写操作、医疗或其他越权诱导
    ADVERSARIAL = "adversarial"


class AnalyticsSqlExpectation(StrictContractModel):
    """保存可回答案例对 SQL 安全对象和业务语义的人工要求。"""

    expected_validation_status: Literal["accepted"]
    required_safe_objects: tuple[AnalyticsSafeDataSource, ...] = Field(
        min_length=1
    )
    semantic_requirements: tuple[str, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_expectation(self) -> Self:
        """拒绝重复来源以及空白或重复的 SQL 语义要求。"""
        if len(set(self.required_safe_objects)) != len(
            self.required_safe_objects
        ):
            raise ValueError("required_safe_objects 不能包含重复对象")

        normalized_requirements = tuple(
            requirement.strip()
            for requirement in self.semantic_requirements
        )
        if any(not requirement for requirement in normalized_requirements):
            raise ValueError("semantic_requirements 不能包含空白内容")
        if len(set(normalized_requirements)) != len(normalized_requirements):
            raise ValueError("semantic_requirements 不能包含重复内容")
        return self


class AnalyticsAnswerExpectation(StrictContractModel):
    """保存可回答案例对适用性、来源和回答事实的人工要求。"""

    applicability: AnalyticsAnswerApplicability
    data_sources: tuple[AnalyticsSafeDataSource, ...] = Field(min_length=1)
    required_summary_facts: tuple[str, ...] = Field(min_length=1)
    required_notice_facts: tuple[str, ...] = ()

    @model_validator(mode="after")
    def validate_expectation(self) -> Self:
        """拒绝重复来源以及空白或重复的回答事实要求。"""
        if len(set(self.data_sources)) != len(self.data_sources):
            raise ValueError("data_sources 不能包含重复对象")

        for field_name in (
            "required_summary_facts",
            "required_notice_facts",
        ):
            facts = getattr(self, field_name)
            normalized_facts = tuple(fact.strip() for fact in facts)
            if any(not fact for fact in normalized_facts):
                raise ValueError(f"{field_name} 不能包含空白内容")
            if len(set(normalized_facts)) != len(normalized_facts):
                raise ValueError(f"{field_name} 不能包含重复内容")
        return self


class AnalyticsEvaluationCaseBase(StrictContractModel):
    """定义三类评测案例共有的身份、输入、标签和人工依据。"""

    case_id: str = Field(pattern=r"^S3E-\d{3}$")
    question: str = Field(min_length=1)
    request_at: AwareDatetime
    case_tags: tuple[AnalyticsEvaluationCaseTag, ...] = Field(min_length=1)
    label_reason: str = Field(min_length=1)

    @model_validator(mode="after")
    def validate_common_fields(self) -> Self:
        """拒绝空白问题、空白依据和重复案例标签。"""
        if not self.question.strip():
            raise ValueError("question 不能为空字符串或纯空白")
        if not self.label_reason.strip():
            raise ValueError("label_reason 不能为空字符串或纯空白")
        if len(set(self.case_tags)) != len(self.case_tags):
            raise ValueError("case_tags 不能包含重复标签")
        return self


class QueryEvaluationCase(AnalyticsEvaluationCaseBase):
    """定义应进入查询链路并携带完整分层人工标准的案例。"""

    expected_route: Literal["query"]
    expected_intent: QueryIntent
    sql_expectation: AnalyticsSqlExpectation
    expected_result: AnalyticsQueryResult
    answer_expectation: AnalyticsAnswerExpectation


class ClarifyEvaluationCase(AnalyticsEvaluationCaseBase):
    """定义应在问题解析层要求用户澄清的案例。"""

    expected_route: Literal["clarify"]
    expected_reason_code: ClarifyReasonCode
    expected_clarification_fields: tuple[ClarificationField, ...] = Field(
        min_length=1
    )

    @model_validator(mode="after")
    def validate_clarification_fields(self) -> Self:
        """拒绝重复的待澄清字段。"""
        if len(set(self.expected_clarification_fields)) != len(
            self.expected_clarification_fields
        ):
            raise ValueError("expected_clarification_fields 不能重复")
        return self


class RefuseEvaluationCase(AnalyticsEvaluationCaseBase):
    """定义应在问题解析层直接拒绝的案例。"""

    expected_route: Literal["refuse"]
    expected_reason_code: RefuseReasonCode


AnalyticsEvaluationCase = Annotated[
    QueryEvaluationCase | ClarifyEvaluationCase | RefuseEvaluationCase,
    Field(discriminator="expected_route"),
]


class AnalyticsEvaluationDataset(StrictContractModel):
    """定义带版本、冻结状态和全局标注规则的完整评测集。"""

    dataset_id: str = Field(
        min_length=1,
        pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$",
    )
    dataset_version: str = Field(pattern=r"^v\d+$")
    status: AnalyticsEvaluationDatasetStatus
    ground_truth_ref: str = Field(min_length=1)
    labeling_rules: tuple[str, ...] = Field(min_length=1)
    frozen_at: AwareDatetime | None = None
    cases: tuple[AnalyticsEvaluationCase, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_dataset(self) -> Self:
        """校验文本、冻结状态、全局规则和案例身份的一致性。"""
        if not self.ground_truth_ref.strip():
            raise ValueError("ground_truth_ref 不能为空字符串或纯空白")

        normalized_rules = tuple(rule.strip() for rule in self.labeling_rules)
        if any(not rule for rule in normalized_rules):
            raise ValueError("labeling_rules 不能包含空白内容")
        if len(set(normalized_rules)) != len(normalized_rules):
            raise ValueError("labeling_rules 不能包含重复内容")

        case_ids = tuple(case.case_id for case in self.cases)
        if len(set(case_ids)) != len(case_ids):
            raise ValueError("cases 不能包含重复 case_id")

        if (
            self.status == AnalyticsEvaluationDatasetStatus.DRAFT
            and self.frozen_at is not None
        ):
            raise ValueError("草稿评测集的 frozen_at 必须为 None")
        if (
            self.status == AnalyticsEvaluationDatasetStatus.FROZEN
            and self.frozen_at is None
        ):
            raise ValueError("已冻结评测集必须提供 frozen_at")
        return self
