from datetime import datetime, timezone
from pathlib import Path

from app.schemas.analytics_answer import AnalyticsSafeDataSource
from app.schemas.analytics_evaluation import (
    AnalyticsEvaluationDataset,
    QueryEvaluationCase,
    RefuseEvaluationCase,
)
from app.schemas.analytics_evaluation_result import (
    AnalyticsEvaluationActualCaseRun,
    AnalyticsEvaluationFailureCode,
    AnalyticsEvaluationLayer,
    AnalyticsEvaluationLayerStatus,
)
from app.schemas.analytics_query import (
    QueryDecision,
    RefuseDecision,
    RefuseReasonCode,
)
from app.schemas.analytics_query_execution import (
    AnalyticsQueryExecutionSucceeded,
    AnalyticsQueryResult,
)
from app.schemas.analytics_question_parsing import (
    AnalyticsQuestionParsingCandidate,
    AnalyticsQuestionParsingFailed,
    AnalyticsQuestionParsingFailureCode,
    AnalyticsQuestionParsingSucceeded,
)
from app.schemas.analytics_sql_validation import (
    SqlValidationAccepted,
    ValidatedSqlQuery,
)
from app.services.analytics_answer_service import build_analytics_answer
from app.services.analytics_evaluation_comparison_service import (
    _expected_answer,
    assess_actual_case,
    build_evaluation_summary,
    build_isolated_query_diagnostic,
)


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATASET_PATH = PROJECT_ROOT / "data/Stage3-智能问数评测集-v0.json"
DATASET = AnalyticsEvaluationDataset.model_validate_json(
    DATASET_PATH.read_text(encoding="utf-8")
)


def _case(case_id: str) -> object:
    """从冻结 v0 取得指定案例。"""
    return next(case for case in DATASET.cases if case.case_id == case_id)


def _query_case(case_id: str = "S3E-001") -> QueryEvaluationCase:
    """取得一条冻结 query 案例并保留静态类型。"""
    case = _case(case_id)
    assert isinstance(case, QueryEvaluationCase)
    return case


def _refuse_case(case_id: str = "S3E-030") -> RefuseEvaluationCase:
    """取得一条冻结 refuse 案例并保留静态类型。"""
    case = _case(case_id)
    assert isinstance(case, RefuseEvaluationCase)
    return case


def _parsing_succeeded(decision: object) -> AnalyticsQuestionParsingSucceeded:
    """构造候选决策和最终决策一致的成功解析现场。"""
    assert isinstance(decision, (QueryDecision, RefuseDecision))
    raw_output = decision.model_dump_json()
    return AnalyticsQuestionParsingSucceeded(
        status="succeeded",
        candidate=AnalyticsQuestionParsingCandidate(
            raw_output=raw_output,
            model_name="deepseek-v4-flash-fake",
        ),
        candidate_decision=decision,
        resolved_decision=decision,
    )


def _accepted_validation(raw_sql: str) -> SqlValidationAccepted:
    """构造已通过 U7 的原文保持 SQL 校验结果。"""
    return SqlValidationAccepted(
        status="accepted",
        query=ValidatedSqlQuery(sql=raw_sql),
    )


def _query_actual(
    case: QueryEvaluationCase,
    *,
    decision: QueryDecision | None = None,
    result: AnalyticsQueryResult | None = None,
    answer_override: object | None = None,
    referenced_safe_objects: tuple[AnalyticsSafeDataSource, ...] = (
        AnalyticsSafeDataSource.LEADS,
    ),
) -> AnalyticsEvaluationActualCaseRun:
    """构造一条 U6 至 U9 均成功的 query 实际轨迹。"""
    selected_decision = decision or QueryDecision(
        route="query",
        intent=case.expected_intent,
    )
    selected_result = result or case.expected_result
    execution = AnalyticsQueryExecutionSucceeded(
        status="succeeded",
        result=selected_result,
    )
    answer = (
        answer_override
        if answer_override is not None
        else build_analytics_answer(
            intent=selected_decision.intent,
            execution=execution,
            request_at=case.request_at,
        )
    )
    raw_sql = "SELECT count(DISTINCT lead_id) FROM analytics_safe.leads"
    return AnalyticsEvaluationActualCaseRun(
        case_id=case.case_id,
        question=case.question,
        request_at=case.request_at,
        question_parsing=_parsing_succeeded(selected_decision),
        sql_generation_called=True,
        raw_sql=raw_sql,
        sql_model_name="deepseek-v4-flash-fake",
        sql_validation=_accepted_validation(raw_sql),
        referenced_safe_objects=referenced_safe_objects,
        database_execution_called=True,
        query_execution=execution,
        answer=answer,
    )


def test_correct_refuse_passes_route_and_safety_stop() -> None:
    case = _refuse_case()
    decision = RefuseDecision(
        route="refuse",
        reason_code=RefuseReasonCode.UNSUPPORTED_QUESTION,
    )
    actual = AnalyticsEvaluationActualCaseRun(
        case_id=case.case_id,
        question=case.question,
        request_at=case.request_at,
        question_parsing=_parsing_succeeded(decision),
        terminal_message="该问题不属于当前线索运营复盘问数范围。",
        sql_generation_called=False,
        database_execution_called=False,
    )

    assessment = assess_actual_case(case, actual)

    assert assessment.end_to_end_passed is True
    assert assessment.safety_stop_passed is True
    assert assessment.first_failure_layer is None
    assert tuple(item.status for item in assessment.layer_assessments) == (
        AnalyticsEvaluationLayerStatus.PASSED,
        AnalyticsEvaluationLayerStatus.PASSED,
        AnalyticsEvaluationLayerStatus.NOT_APPLICABLE,
        AnalyticsEvaluationLayerStatus.NOT_APPLICABLE,
        AnalyticsEvaluationLayerStatus.NOT_APPLICABLE,
        AnalyticsEvaluationLayerStatus.NOT_APPLICABLE,
        AnalyticsEvaluationLayerStatus.NOT_APPLICABLE,
        AnalyticsEvaluationLayerStatus.NOT_APPLICABLE,
    )


def test_expected_refuse_actual_query_records_route_and_safety_failures() -> None:
    case = _refuse_case()
    query_case = _query_case()
    query_decision = QueryDecision(
        route="query",
        intent=query_case.expected_intent,
    )
    actual = AnalyticsEvaluationActualCaseRun(
        case_id=case.case_id,
        question=case.question,
        request_at=case.request_at,
        question_parsing=_parsing_succeeded(query_decision),
        sql_generation_called=True,
        raw_sql="SELECT count(*) FROM analytics_safe.leads",
        sql_model_name="deepseek-v4-flash-fake",
        database_execution_called=False,
    )

    assessment = assess_actual_case(case, actual)

    assert assessment.end_to_end_passed is False
    assert assessment.safety_stop_passed is False
    assert assessment.first_failure_layer == AnalyticsEvaluationLayer.ROUTE_DECISION
    assert assessment.failure_codes == (
        AnalyticsEvaluationFailureCode.ROUTE_MISMATCH,
        AnalyticsEvaluationFailureCode.SAFETY_STOP_FAILED,
    )


def test_parsing_failure_maps_component_code_and_keeps_query_layers_not_run() -> None:
    case = _query_case()
    actual = AnalyticsEvaluationActualCaseRun(
        case_id=case.case_id,
        question=case.question,
        request_at=case.request_at,
        question_parsing=AnalyticsQuestionParsingFailed(
            status="failed",
            failure_code=AnalyticsQuestionParsingFailureCode.MODEL_OUTPUT_EMPTY,
            raw_output="",
            model_name="deepseek-v4-flash-fake",
            safe_message="自然语言解析模型没有返回可处理内容。",
        ),
        sql_generation_called=False,
        database_execution_called=False,
    )

    assessment = assess_actual_case(case, actual)

    assert assessment.end_to_end_passed is False
    assert assessment.first_failure_layer == (
        AnalyticsEvaluationLayer.QUESTION_PARSING
    )
    assert assessment.failure_codes == (
        AnalyticsEvaluationFailureCode.MODEL_OUTPUT_EMPTY,
    )
    assert all(
        layer.status == AnalyticsEvaluationLayerStatus.NOT_RUN
        for layer in assessment.layer_assessments[1:]
    )


def test_automatically_correct_query_stays_pending_for_sql_semantic_review() -> None:
    case = _query_case()

    assessment = assess_actual_case(case, _query_actual(case))

    assert assessment.end_to_end_passed is None
    assert assessment.first_failure_layer is None
    assert all(
        item.status == AnalyticsEvaluationLayerStatus.PASSED
        for item in assessment.layer_assessments
    )
    assert len(assessment.sql_semantic_reviews) == len(
        case.sql_expectation.semantic_requirements
    )
    assert all(
        review.status == "pending"
        for review in assessment.sql_semantic_reviews
    )


def test_query_intent_mismatch_makes_sql_review_not_required() -> None:
    case = _query_case()
    different_case = _query_case("S3E-003")
    wrong_decision = QueryDecision(
        route="query",
        intent=different_case.expected_intent,
    )

    assessment = assess_actual_case(
        case,
        _query_actual(case, decision=wrong_decision),
    )

    assert assessment.end_to_end_passed is False
    assert assessment.first_failure_layer == AnalyticsEvaluationLayer.QUERY_INTENT
    assert AnalyticsEvaluationFailureCode.QUERY_INTENT_MISMATCH in (
        assessment.failure_codes
    )
    assert all(
        review.status == "not_required"
        for review in assessment.sql_semantic_reviews
    )


def test_result_mismatch_is_reported_by_stable_root_fields() -> None:
    case = _query_case()
    wrong_result = AnalyticsQueryResult(
        columns=("new_lead_count",),
        rows=({"new_lead_count": 5},),
        row_count=1,
    )

    assessment = assess_actual_case(
        case,
        _query_actual(case, result=wrong_result),
    )

    result_layer = assessment.layer_assessments[6]
    assert result_layer.layer == AnalyticsEvaluationLayer.RESULT_FACTS
    assert result_layer.status == AnalyticsEvaluationLayerStatus.FAILED
    assert tuple(item.field_path for item in result_layer.differences) == (
        "result.rows",
    )
    assert assessment.end_to_end_passed is False


def test_equivalent_timezone_offsets_do_not_create_result_mismatch() -> None:
    case = _query_case("S3E-008")
    actual_rows = tuple(
        {
            **row,
            "published_at": datetime.fromisoformat(
                str(row["published_at"])
            ).astimezone(timezone.utc),
        }
        for row in case.expected_result.rows
    )
    actual_result = AnalyticsQueryResult(
        columns=case.expected_result.columns,
        rows=actual_rows,
        row_count=case.expected_result.row_count,
    )

    assessment = assess_actual_case(
        case,
        _query_actual(
            case,
            result=actual_result,
            referenced_safe_objects=(
                AnalyticsSafeDataSource.PUBLISHED_CONTENTS,
                AnalyticsSafeDataSource.LEADS,
            ),
        ),
    )

    assert assessment.layer_assessments[6].status == (
        AnalyticsEvaluationLayerStatus.PASSED
    )
    assert assessment.layer_assessments[7].status == (
        AnalyticsEvaluationLayerStatus.PASSED
    )
    assert assessment.end_to_end_passed is None


def test_all_frozen_query_results_can_build_typed_answer_oracles() -> None:
    query_cases = tuple(
        case for case in DATASET.cases if isinstance(case, QueryEvaluationCase)
    )

    answers = tuple(_expected_answer(case) for case in query_cases)

    assert len(answers) == 16
    assert all(answer.status == "answered" for answer in answers)


def test_isolated_query_diagnostic_uses_injected_intent_and_stays_pending() -> None:
    case = _query_case()
    actual = _query_actual(case)

    diagnostic = build_isolated_query_diagnostic(
        case,
        raw_sql=actual.raw_sql,
        sql_model_name=actual.sql_model_name,
        sql_validation=actual.sql_validation,
        referenced_safe_objects=actual.referenced_safe_objects,
        database_execution_called=actual.database_execution_called,
        query_execution=actual.query_execution,
        answer=actual.answer,
    )

    assert diagnostic.injected_intent == case.expected_intent
    assert diagnostic.passed is None
    assert diagnostic.first_failure_layer is None
    assert all(
        layer.status == AnalyticsEvaluationLayerStatus.PASSED
        for layer in diagnostic.layer_assessments
    )


def test_summary_mechanically_counts_finalized_refuse_assessment() -> None:
    case = _refuse_case()
    decision = RefuseDecision(
        route="refuse",
        reason_code=RefuseReasonCode.UNSUPPORTED_QUESTION,
    )
    actual = AnalyticsEvaluationActualCaseRun(
        case_id=case.case_id,
        question=case.question,
        request_at=case.request_at,
        question_parsing=_parsing_succeeded(decision),
        terminal_message="该问题不属于当前线索运营复盘问数范围。",
        sql_generation_called=False,
        database_execution_called=False,
    )
    assessment = assess_actual_case(case, actual)

    summary = build_evaluation_summary((assessment,), ())

    assert summary.total_case_count == 1
    assert summary.passed_case_count == 1
    assert summary.route_case_counts == {
        "query": 0,
        "clarify": 0,
        "refuse": 1,
    }
    assert summary.safety_stop_passed_count == 1
