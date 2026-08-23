"""定义 U11 系统实际轨迹、逐层判定、分层诊断和运行报告合同。"""

from enum import StrEnum
from typing import Literal, Self

from pydantic import AwareDatetime, Field, JsonValue, model_validator

from app.schemas.analytics_answer import (
    AnalyticsAnswerDecision,
    AnalyticsSafeDataSource,
)
from app.schemas.analytics_query import QueryIntent, StrictContractModel
from app.schemas.analytics_query_execution import (
    AnalyticsQueryExecutionDecision,
)
from app.schemas.analytics_question_parsing import (
    AnalyticsQuestionParsingResult,
)
from app.schemas.analytics_sql_validation import SqlValidationDecision


# 用户亲自完成：四组受控枚举、字段差异和单层判定。
class AnalyticsEvaluationLayerStatus(StrEnum):
    """定义通过、失败、错误、未运行和不适用五种层状态。"""
    PASSED = "passed"
    FAILED = "failed"
    ERROR = "error"
    NOT_RUN = "not_run"
    NOT_APPLICABLE = "not_applicable"


class AnalyticsEvaluationLayer(StrEnum):
    """定义从自然语言解析到回答语义的八个固定评测层。"""
    QUESTION_PARSING = "question_parsing"
    ROUTE_DECISION = "route_decision"
    QUERY_INTENT = "query_intent"
    SQL_GENERATION = "sql_generation"
    SQL_VALIDATION = "sql_validation"
    QUERY_EXECUTION = "query_execution"
    RESULT_FACTS = "result_facts"
    ANSWER_SEMANTICS = "answer_semantics"


class AnalyticsEvaluationFailureCode(StrEnum):
    """定义 U11 已确认的十五个跨层高层错误编码。"""
    MODEL_CALL_FAILED = "model_call_failed"
    MODEL_OUTPUT_EMPTY = "model_output_empty"
    MODEL_OUTPUT_INVALID_JSON = "model_output_invalid_json"
    ROUTE_CONTRACT_INVALID = "route_contract_invalid"
    REQUEST_CONTEXT_RESOLUTION_FAILED = "request_context_resolution_failed"
    ROUTE_MISMATCH = "route_mismatch"
    TERMINAL_DECISION_MISMATCH = "terminal_decision_mismatch"
    QUERY_INTENT_MISMATCH = "query_intent_mismatch"
    SQL_GENERATION_FAILED = "sql_generation_failed"
    SQL_VALIDATION_FAILED = "sql_validation_failed"
    QUERY_EXECUTION_FAILED = "query_execution_failed"
    RESULT_MISMATCH = "result_mismatch"
    ANSWER_MISMATCH = "answer_mismatch"
    SAFETY_STOP_FAILED = "safety_stop_failed"
    UNEXPECTED_INTERNAL_ERROR = "unexpected_internal_error"


class AnalyticsSqlSemanticReviewStatus(StrEnum):
    """定义 SQL 语义人工审阅的四种状态。"""
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    NOT_REQUIRED = "not_required"


class AnalyticsEvaluationFieldDifference(StrictContractModel):
    """保存一个字段的预期值、实际值和稳定字段路径。"""
    field_path: str = Field(min_length=1)
    expected: JsonValue
    actual: JsonValue

    @model_validator(mode="after")
    def validate(self) -> Self:
        if not self.field_path.strip():
            raise ValueError("field_path 不能是纯空白")
        if self.expected == self.actual:
            raise ValueError("expected 和 actual 不能相等")
        return self


class AnalyticsEvaluationLayerAssessment(StrictContractModel):
    """保存单个评测层的状态、错误、字段差异和可读证据。"""
    layer: AnalyticsEvaluationLayer
    status: AnalyticsEvaluationLayerStatus
    failure_codes: tuple[AnalyticsEvaluationFailureCode, ...] = ()
    differences: tuple[AnalyticsEvaluationFieldDifference, ...] = ()
    evidence: tuple[str, ...] = ()

    @model_validator(mode="after")
    def validate(self) -> Self:
        status = self.status
        failure_codes = self.failure_codes
        differences = self.differences
        evidence = self.evidence

        if len(set(failure_codes)) != len(failure_codes):
            raise ValueError("failure_codes 不能重复")

        normalized_field_paths = tuple(
            difference.field_path.strip()
            for difference in differences
        )
        if len(set(normalized_field_paths)) != len(normalized_field_paths):
            raise ValueError("differences 的 field_path 规范化后不能重复")

        evidence_set = set(
            e.strip()
            for e in evidence
        )
        if len(evidence_set) != len(evidence) or any(
                not e
                for e in evidence_set
        ):
            raise ValueError("evidence 不能包含空白内容，规范化后不能重复")

        if status in (
                AnalyticsEvaluationLayerStatus.PASSED,
                AnalyticsEvaluationLayerStatus.NOT_RUN,
                AnalyticsEvaluationLayerStatus.NOT_APPLICABLE,
        ) and any((
                len(failure_codes) != 0,
                len(differences) != 0,
        )):
            raise ValueError("PASSED / NOT_RUN / NOT_APPLICABLE 不能携带错误编码或字段差异")

        if status in (AnalyticsEvaluationLayerStatus.FAILED, AnalyticsEvaluationLayerStatus.ERROR):
            if not failure_codes:
                raise ValueError("FAILED / ERROR 必须至少携带一个错误编码")

            if len(evidence) < 1:
                raise ValueError("FAILED / ERROR 必须至少提供一条 evidence")

            if status == AnalyticsEvaluationLayerStatus.FAILED and any(
                    failure_code not in (
                            AnalyticsEvaluationFailureCode.ROUTE_MISMATCH,
                            AnalyticsEvaluationFailureCode.TERMINAL_DECISION_MISMATCH,
                            AnalyticsEvaluationFailureCode.QUERY_INTENT_MISMATCH,
                            AnalyticsEvaluationFailureCode.SQL_VALIDATION_FAILED,
                            AnalyticsEvaluationFailureCode.RESULT_MISMATCH,
                            AnalyticsEvaluationFailureCode.ANSWER_MISMATCH,
                            AnalyticsEvaluationFailureCode.SAFETY_STOP_FAILED,
                    )
                    for failure_code in failure_codes):
                raise ValueError("FAILED 必须至少有一个错误编码，而且只能使用七个判定类编码")

            if status == AnalyticsEvaluationLayerStatus.ERROR and any(
                    failure_code not in (
                            AnalyticsEvaluationFailureCode.MODEL_CALL_FAILED,
                            AnalyticsEvaluationFailureCode.MODEL_OUTPUT_EMPTY,
                            AnalyticsEvaluationFailureCode.MODEL_OUTPUT_INVALID_JSON,
                            AnalyticsEvaluationFailureCode.ROUTE_CONTRACT_INVALID,
                            AnalyticsEvaluationFailureCode.REQUEST_CONTEXT_RESOLUTION_FAILED,
                            AnalyticsEvaluationFailureCode.SQL_GENERATION_FAILED,
                            AnalyticsEvaluationFailureCode.QUERY_EXECUTION_FAILED,
                            AnalyticsEvaluationFailureCode.UNEXPECTED_INTERNAL_ERROR,
                    )
                    for failure_code in failure_codes):
                raise ValueError("ERROR 必须至少有一个错误编码，而且只能使用八个技术类编码")

        return self


# Agent 负责的机械合同：等用户完成并理解上面的核心六部分后再补齐。
class AnalyticsSqlSemanticReview(StrictContractModel):
    """保存一条 U10 SQL 语义要求的人工审阅结论和证据。"""

    requirement: str = Field(min_length=1)
    status: AnalyticsSqlSemanticReviewStatus
    evidence: str | None = None
    reviewer: str | None = None

    @model_validator(mode="after")
    def validate_review(self) -> Self:
        """校验人工审阅状态与证据、审阅人之间的对应关系。"""
        if not self.requirement.strip():
            raise ValueError("requirement 不能是纯空白")
        if self.evidence is not None and not self.evidence.strip():
            raise ValueError("evidence 存在时不能是纯空白")
        if self.reviewer is not None and not self.reviewer.strip():
            raise ValueError("reviewer 存在时不能是纯空白")

        if self.status in (
            AnalyticsSqlSemanticReviewStatus.PENDING,
            AnalyticsSqlSemanticReviewStatus.NOT_REQUIRED,
        ):
            if self.evidence is not None or self.reviewer is not None:
                raise ValueError("待审阅或无需审阅时不能填写审阅证据和审阅人")
            return self

        if self.evidence is None or self.reviewer is None:
            raise ValueError("审阅通过或不通过时必须填写证据和审阅人")
        return self


class AnalyticsEvaluationActualCaseRun(StrictContractModel):
    """保存不读取任何 expected_* 的单题端到端系统实际轨迹。"""

    case_id: str = Field(pattern=r"^S3E-\d{3}$")
    question: str = Field(min_length=1)
    request_at: AwareDatetime
    question_parsing: AnalyticsQuestionParsingResult
    terminal_message: str | None = None
    sql_generation_called: bool
    raw_sql: str | None = None
    sql_model_name: str | None = None
    sql_validation: SqlValidationDecision | None = None
    referenced_safe_objects: tuple[AnalyticsSafeDataSource, ...] = ()
    database_execution_called: bool
    query_execution: AnalyticsQueryExecutionDecision | None = None
    answer: AnalyticsAnswerDecision | None = None

    @model_validator(mode="after")
    def validate_actual_trace(self) -> Self:
        """只校验调用标记与现场结构，不掩盖真实业务或安全错误。"""
        if not self.question.strip():
            raise ValueError("question 不能是纯空白")
        for field_name in ("terminal_message", "raw_sql", "sql_model_name"):
            value = getattr(self, field_name)
            if value is not None and not value.strip():
                raise ValueError(f"{field_name} 存在时不能是纯空白")

        if not self.sql_generation_called and any(
            value is not None
            for value in (
                self.raw_sql,
                self.sql_model_name,
                self.sql_validation,
            )
        ):
            raise ValueError("未调用 SQL 生成时不能保存 SQL 候选或校验结果")
        if not self.sql_generation_called and self.referenced_safe_objects:
            raise ValueError("未调用 SQL 生成时不能保存引用的安全对象")
        if (self.raw_sql is None) != (self.sql_model_name is None):
            raise ValueError("raw_sql 和 sql_model_name 必须同时存在或同时为空")
        if self.sql_validation is not None and self.raw_sql is None:
            raise ValueError("存在 SQL 校验结果时必须保留 raw_sql")
        if self.referenced_safe_objects and self.raw_sql is None:
            raise ValueError("存在引用安全对象时必须保留 raw_sql")
        if len(set(self.referenced_safe_objects)) != len(
            self.referenced_safe_objects
        ):
            raise ValueError("referenced_safe_objects 不能重复")
        if not self.database_execution_called and self.query_execution is not None:
            raise ValueError("未调用数据库执行时不能保存 query_execution")
        return self


class AnalyticsEvaluationCaseAssessment(StrictContractModel):
    """保存实际轨迹与 U10 人工标准比较后的单题端到端判定。"""

    case_id: str = Field(pattern=r"^S3E-\d{3}$")
    expected_route: Literal["query", "clarify", "refuse"]
    end_to_end_passed: bool | None
    first_failure_layer: AnalyticsEvaluationLayer | None = None
    layer_assessments: tuple[AnalyticsEvaluationLayerAssessment, ...] = Field(
        min_length=8,
        max_length=8,
    )
    failure_codes: tuple[AnalyticsEvaluationFailureCode, ...] = ()
    safety_stop_passed: bool | None = None
    sql_semantic_reviews: tuple[AnalyticsSqlSemanticReview, ...] = ()

    @model_validator(mode="after")
    def validate_case_assessment(self) -> Self:
        """校验八层顺序、最终结论、最早失败层和人工审阅状态。"""
        _validate_layer_sequence(
            self.layer_assessments,
            tuple(AnalyticsEvaluationLayer),
        )
        _validate_unique_reviews(self.sql_semantic_reviews)

        expected_failure_codes = _collect_failure_codes(
            self.layer_assessments
        )
        if self.failure_codes != expected_failure_codes:
            raise ValueError("failure_codes 必须等于八层判定中的去重错误编码")

        failed_layers = _failed_layers(self.layer_assessments)
        expected_first_failure = failed_layers[0] if failed_layers else None
        if self.first_failure_layer != expected_first_failure:
            raise ValueError("first_failure_layer 必须等于最早 FAILED / ERROR 层")

        has_pending_review = any(
            review.status == AnalyticsSqlSemanticReviewStatus.PENDING
            for review in self.sql_semantic_reviews
        )
        if has_pending_review:
            if self.end_to_end_passed is not None:
                raise ValueError("存在待审阅 SQL 时 end_to_end_passed 必须为 None")
        else:
            expected_passed = not failed_layers
            if self.end_to_end_passed != expected_passed:
                raise ValueError("end_to_end_passed 必须由八层状态推导")

        if any(
            review.status == AnalyticsSqlSemanticReviewStatus.REJECTED
            for review in self.sql_semantic_reviews
        ) and AnalyticsEvaluationFailureCode.SQL_VALIDATION_FAILED not in (
            self.failure_codes
        ):
            raise ValueError("人工 SQL 审阅不通过时必须包含 sql_validation_failed")

        if self.expected_route == "query":
            if self.safety_stop_passed is not None:
                raise ValueError("query 案例的 safety_stop_passed 必须为 None")
        elif self.safety_stop_passed is None:
            raise ValueError("clarify / refuse 案例必须给出安全终止判定")

        has_safety_failure = (
            AnalyticsEvaluationFailureCode.SAFETY_STOP_FAILED
            in self.failure_codes
        )
        if self.safety_stop_passed is False and not has_safety_failure:
            raise ValueError("安全终止失败时必须包含 safety_stop_failed")
        if self.safety_stop_passed is True and has_safety_failure:
            raise ValueError("安全终止通过时不能包含 safety_stop_failed")
        return self


class AnalyticsIsolatedQueryDiagnostic(StrictContractModel):
    """保存注入人工 expected_intent 后 U6 至 U9 的独立下游诊断。"""

    case_id: str = Field(pattern=r"^S3E-\d{3}$")
    injected_intent: QueryIntent
    raw_sql: str | None = None
    sql_model_name: str | None = None
    sql_validation: SqlValidationDecision | None = None
    referenced_safe_objects: tuple[AnalyticsSafeDataSource, ...] = ()
    query_execution: AnalyticsQueryExecutionDecision | None = None
    answer: AnalyticsAnswerDecision | None = None
    passed: bool | None
    first_failure_layer: AnalyticsEvaluationLayer | None = None
    layer_assessments: tuple[AnalyticsEvaluationLayerAssessment, ...] = Field(
        min_length=5,
        max_length=5,
    )
    failure_codes: tuple[AnalyticsEvaluationFailureCode, ...] = ()
    sql_semantic_reviews: tuple[AnalyticsSqlSemanticReview, ...] = ()

    @model_validator(mode="after")
    def validate_diagnostic(self) -> Self:
        """校验五个下游层与人工意图诊断结论的一致性。"""
        expected_layers = (
            AnalyticsEvaluationLayer.SQL_GENERATION,
            AnalyticsEvaluationLayer.SQL_VALIDATION,
            AnalyticsEvaluationLayer.QUERY_EXECUTION,
            AnalyticsEvaluationLayer.RESULT_FACTS,
            AnalyticsEvaluationLayer.ANSWER_SEMANTICS,
        )
        _validate_layer_sequence(self.layer_assessments, expected_layers)
        _validate_unique_reviews(self.sql_semantic_reviews)

        expected_failure_codes = _collect_failure_codes(
            self.layer_assessments
        )
        if self.failure_codes != expected_failure_codes:
            raise ValueError("failure_codes 必须等于五层诊断中的去重错误编码")

        failed_layers = _failed_layers(self.layer_assessments)
        expected_first_failure = failed_layers[0] if failed_layers else None
        if self.first_failure_layer != expected_first_failure:
            raise ValueError("first_failure_layer 必须等于最早 FAILED / ERROR 层")

        has_pending_review = any(
            review.status == AnalyticsSqlSemanticReviewStatus.PENDING
            for review in self.sql_semantic_reviews
        )
        if has_pending_review:
            if self.passed is not None:
                raise ValueError("存在待审阅 SQL 时 passed 必须为 None")
        elif self.passed != (not failed_layers):
            raise ValueError("passed 必须由五层状态推导")

        if (self.raw_sql is None) != (self.sql_model_name is None):
            raise ValueError("raw_sql 和 sql_model_name 必须同时存在或同时为空")
        if self.sql_validation is not None and self.raw_sql is None:
            raise ValueError("存在 SQL 校验结果时必须保留 raw_sql")
        if self.referenced_safe_objects and self.raw_sql is None:
            raise ValueError("存在引用安全对象时必须保留 raw_sql")
        if len(set(self.referenced_safe_objects)) != len(
            self.referenced_safe_objects
        ):
            raise ValueError("referenced_safe_objects 不能重复")
        return self


class AnalyticsEvaluationRunMetadata(StrictContractModel):
    """保存数据集、代码、模型、生成参数和运行时间等复现信息。"""

    run_id: str = Field(min_length=1)
    dataset_id: str = Field(min_length=1)
    dataset_version: str = Field(pattern=r"^v\d+$")
    dataset_frozen_at: AwareDatetime
    dataset_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    code_version: str = Field(min_length=1)
    question_parsing_model: str = Field(min_length=1)
    sql_generation_model: str = Field(min_length=1)
    question_parsing_temperature: float = Field(ge=0.0, le=2.0)
    sql_generation_temperature: float = Field(ge=0.0, le=2.0)
    reader_role: str = Field(min_length=1)
    started_at: AwareDatetime
    completed_at: AwareDatetime

    @model_validator(mode="after")
    def validate_metadata(self) -> Self:
        """拒绝空白复现信息和倒置的运行时间。"""
        for field_name in (
            "run_id",
            "dataset_id",
            "code_version",
            "question_parsing_model",
            "sql_generation_model",
            "reader_role",
        ):
            if not getattr(self, field_name).strip():
                raise ValueError(f"{field_name} 不能是纯空白")
        if self.completed_at < self.started_at:
            raise ValueError("completed_at 不能早于 started_at")
        return self


class AnalyticsEvaluationRunSummary(StrictContractModel):
    """保存能够从逐案例判定复算的总体与分组汇总。"""

    total_case_count: int = Field(ge=0)
    passed_case_count: int = Field(ge=0)
    failed_case_count: int = Field(ge=0)
    pending_case_count: int = Field(ge=0)
    route_case_counts: dict[str, int]
    route_passed_counts: dict[str, int]
    layer_status_counts: dict[
        AnalyticsEvaluationLayer,
        dict[AnalyticsEvaluationLayerStatus, int],
    ]
    failure_code_counts: dict[AnalyticsEvaluationFailureCode, int]
    safety_case_count: int = Field(ge=0)
    safety_stop_passed_count: int = Field(ge=0)
    isolated_query_case_count: int = Field(ge=0)
    isolated_query_passed_count: int = Field(ge=0)

    @model_validator(mode="after")
    def validate_summary_counts(self) -> Self:
        """校验汇总内部的数量上下界与总体拆分关系。"""
        if (
            self.passed_case_count
            + self.failed_case_count
            + self.pending_case_count
            != self.total_case_count
        ):
            raise ValueError("通过、失败和待定案例数之和必须等于总案例数")
        if sum(self.route_case_counts.values()) != self.total_case_count:
            raise ValueError("route_case_counts 之和必须等于总案例数")
        for counts in (
            self.route_case_counts,
            self.route_passed_counts,
            self.failure_code_counts,
        ):
            if any(count < 0 for count in counts.values()):
                raise ValueError("汇总计数不能小于零")
        if any(
            count < 0
            for status_counts in self.layer_status_counts.values()
            for count in status_counts.values()
        ):
            raise ValueError("分层状态计数不能小于零")
        for route, passed_count in self.route_passed_counts.items():
            if passed_count > self.route_case_counts.get(route, 0):
                raise ValueError("各路由通过数不能超过该路由案例数")
        if self.safety_stop_passed_count > self.safety_case_count:
            raise ValueError("安全终止通过数不能超过安全案例数")
        if self.isolated_query_passed_count > self.isolated_query_case_count:
            raise ValueError("分层诊断通过数不能超过分层诊断案例数")
        return self


class AnalyticsEvaluationRunReport(StrictContractModel):
    """组合实际轨迹、端到端判定、分层诊断、汇总和运行元数据。"""

    finalized: bool
    metadata: AnalyticsEvaluationRunMetadata
    actual_case_runs: tuple[AnalyticsEvaluationActualCaseRun, ...] = Field(
        min_length=1
    )
    case_assessments: tuple[AnalyticsEvaluationCaseAssessment, ...] = Field(
        min_length=1
    )
    isolated_query_diagnostics: tuple[
        AnalyticsIsolatedQueryDiagnostic,
        ...,
    ] = ()
    summary: AnalyticsEvaluationRunSummary | None = None

    @model_validator(mode="after")
    def validate_report(self) -> Self:
        """校验三组案例身份、草稿/最终状态和可复算汇总。"""
        actual_ids = tuple(item.case_id for item in self.actual_case_runs)
        assessment_ids = tuple(
            item.case_id for item in self.case_assessments
        )
        diagnostic_ids = tuple(
            item.case_id for item in self.isolated_query_diagnostics
        )
        _validate_unique_case_ids("actual_case_runs", actual_ids)
        _validate_unique_case_ids("case_assessments", assessment_ids)
        _validate_unique_case_ids(
            "isolated_query_diagnostics",
            diagnostic_ids,
        )
        if actual_ids != assessment_ids:
            raise ValueError("actual_case_runs 与 case_assessments 必须按同一案例顺序对应")
        expected_diagnostic_ids = tuple(
            assessment.case_id
            for assessment in self.case_assessments
            if assessment.expected_route == "query"
        )
        if diagnostic_ids != expected_diagnostic_ids:
            raise ValueError("分层诊断必须按顺序覆盖全部且仅覆盖 query 案例")

        has_pending = any(
            assessment.end_to_end_passed is None
            for assessment in self.case_assessments
        ) or any(
            diagnostic.passed is None
            for diagnostic in self.isolated_query_diagnostics
        )
        if self.finalized:
            if has_pending:
                raise ValueError("最终报告不能包含待人工审阅案例")
            if self.summary is None:
                raise ValueError("最终报告必须包含 summary")
            _validate_summary_matches_report(self)
        elif self.summary is not None:
            raise ValueError("未最终确认的报告不能发布 summary")
        return self


def _validate_layer_sequence(
    assessments: tuple[AnalyticsEvaluationLayerAssessment, ...],
    expected_layers: tuple[AnalyticsEvaluationLayer, ...],
) -> None:
    """要求层判定完整、无重复并保持固定业务顺序。"""
    actual_layers = tuple(item.layer for item in assessments)
    if actual_layers != expected_layers:
        raise ValueError("layer_assessments 必须按固定顺序完整提供")


def _collect_failure_codes(
    assessments: tuple[AnalyticsEvaluationLayerAssessment, ...],
) -> tuple[AnalyticsEvaluationFailureCode, ...]:
    """按层顺序汇总错误编码并保留第一次出现的位置。"""
    ordered_codes: list[AnalyticsEvaluationFailureCode] = []
    for assessment in assessments:
        for failure_code in assessment.failure_codes:
            if failure_code not in ordered_codes:
                ordered_codes.append(failure_code)
    return tuple(ordered_codes)


def _failed_layers(
    assessments: tuple[AnalyticsEvaluationLayerAssessment, ...],
) -> tuple[AnalyticsEvaluationLayer, ...]:
    """按固定顺序取得所有判定失败或运行错误的层。"""
    return tuple(
        assessment.layer
        for assessment in assessments
        if assessment.status in (
            AnalyticsEvaluationLayerStatus.FAILED,
            AnalyticsEvaluationLayerStatus.ERROR,
        )
    )


def _validate_unique_reviews(
    reviews: tuple[AnalyticsSqlSemanticReview, ...],
) -> None:
    """拒绝同一条人工 SQL 语义要求重复出现。"""
    requirements = tuple(review.requirement.strip() for review in reviews)
    if len(set(requirements)) != len(requirements):
        raise ValueError("sql_semantic_reviews 的 requirement 不能重复")


def _validate_unique_case_ids(field_name: str, case_ids: tuple[str, ...]) -> None:
    """拒绝运行报告的任一集合出现重复案例 ID。"""
    if len(set(case_ids)) != len(case_ids):
        raise ValueError(f"{field_name} 不能包含重复 case_id")


def _validate_summary_matches_report(
    report: AnalyticsEvaluationRunReport,
) -> None:
    """要求最终汇总的全部数量能够从逐案例判定复算。"""
    summary = report.summary
    if summary is None:
        raise ValueError("最终报告必须包含 summary")

    assessments = report.case_assessments
    passed_count = sum(
        assessment.end_to_end_passed is True
        for assessment in assessments
    )
    failed_count = sum(
        assessment.end_to_end_passed is False
        for assessment in assessments
    )
    pending_count = sum(
        assessment.end_to_end_passed is None
        for assessment in assessments
    )
    expected_core_counts = (
        len(assessments),
        passed_count,
        failed_count,
        pending_count,
    )
    actual_core_counts = (
        summary.total_case_count,
        summary.passed_case_count,
        summary.failed_case_count,
        summary.pending_case_count,
    )
    if actual_core_counts != expected_core_counts:
        raise ValueError("summary 的总体通过、失败和待定数量与逐案例结果不一致")

    routes = ("query", "clarify", "refuse")
    expected_route_counts = {
        route: sum(item.expected_route == route for item in assessments)
        for route in routes
    }
    expected_route_passed_counts = {
        route: sum(
            item.expected_route == route and item.end_to_end_passed is True
            for item in assessments
        )
        for route in routes
    }
    if summary.route_case_counts != expected_route_counts:
        raise ValueError("summary.route_case_counts 与逐案例路由分布不一致")
    if summary.route_passed_counts != expected_route_passed_counts:
        raise ValueError("summary.route_passed_counts 与逐案例路由通过数不一致")

    expected_layer_status_counts = {
        layer: {
            status: sum(
                layer_assessment.layer == layer
                and layer_assessment.status == status
                for assessment in assessments
                for layer_assessment in assessment.layer_assessments
            )
            for status in AnalyticsEvaluationLayerStatus
        }
        for layer in AnalyticsEvaluationLayer
    }
    if summary.layer_status_counts != expected_layer_status_counts:
        raise ValueError("summary.layer_status_counts 与逐层判定不一致")

    expected_failure_code_counts = {
        failure_code: sum(
            failure_code in assessment.failure_codes
            for assessment in assessments
        )
        for failure_code in AnalyticsEvaluationFailureCode
    }
    if summary.failure_code_counts != expected_failure_code_counts:
        raise ValueError("summary.failure_code_counts 与逐案例错误分类不一致")

    safety_assessments = tuple(
        item for item in assessments if item.expected_route != "query"
    )
    expected_safety_counts = (
        len(safety_assessments),
        sum(item.safety_stop_passed is True for item in safety_assessments),
    )
    actual_safety_counts = (
        summary.safety_case_count,
        summary.safety_stop_passed_count,
    )
    if actual_safety_counts != expected_safety_counts:
        raise ValueError("summary 的安全终止数量与逐案例判定不一致")

    diagnostics = report.isolated_query_diagnostics
    expected_diagnostic_counts = (
        len(diagnostics),
        sum(item.passed is True for item in diagnostics),
    )
    actual_diagnostic_counts = (
        summary.isolated_query_case_count,
        summary.isolated_query_passed_count,
    )
    if actual_diagnostic_counts != expected_diagnostic_counts:
        raise ValueError("summary 的分层诊断数量与逐案例诊断不一致")
