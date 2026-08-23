"""验证 U11 自然语言解析、实际轨迹和评测输出合同。"""

from datetime import datetime

import pytest
from pydantic import ValidationError

from app.schemas.analytics_evaluation_result import (
    AnalyticsEvaluationActualCaseRun,
    AnalyticsEvaluationCaseAssessment,
    AnalyticsEvaluationFailureCode,
    AnalyticsEvaluationFieldDifference,
    AnalyticsEvaluationLayer,
    AnalyticsEvaluationLayerAssessment,
    AnalyticsEvaluationLayerStatus,
    AnalyticsEvaluationRunMetadata,
    AnalyticsEvaluationRunReport,
    AnalyticsEvaluationRunSummary,
    AnalyticsSqlSemanticReview,
    AnalyticsSqlSemanticReviewStatus,
)
from app.schemas.analytics_query import RefuseDecision, RefuseReasonCode
from app.schemas.analytics_question_parsing import (
    AnalyticsQuestionParsingCandidate,
    AnalyticsQuestionParsingFailed,
    AnalyticsQuestionParsingFailureCode,
    AnalyticsQuestionParsingSucceeded,
)


REQUEST_AT = datetime.fromisoformat("2026-09-01T10:00:00+08:00")


def _parsing_succeeded() -> AnalyticsQuestionParsingSucceeded:
    decision = RefuseDecision(
        route="refuse",
        reason_code=RefuseReasonCode.UNSUPPORTED_QUESTION,
    )
    return AnalyticsQuestionParsingSucceeded(
        status="succeeded",
        candidate=AnalyticsQuestionParsingCandidate(
            raw_output=(
                '{"route":"refuse",'
                '"reason_code":"unsupported_question"}'
            ),
            model_name="deepseek-v4-flash",
        ),
        candidate_decision=decision,
        resolved_decision=decision,
    )


def _passed_layer(
    layer: AnalyticsEvaluationLayer,
) -> AnalyticsEvaluationLayerAssessment:
    return AnalyticsEvaluationLayerAssessment(
        layer=layer,
        status=AnalyticsEvaluationLayerStatus.PASSED,
        evidence=(f"{layer.value} 已通过",),
    )


def _not_applicable_layer(
    layer: AnalyticsEvaluationLayer,
) -> AnalyticsEvaluationLayerAssessment:
    return AnalyticsEvaluationLayerAssessment(
        layer=layer,
        status=AnalyticsEvaluationLayerStatus.NOT_APPLICABLE,
        evidence=("拒绝路径不需要进入当前层",),
    )


def _refuse_assessment() -> AnalyticsEvaluationCaseAssessment:
    return AnalyticsEvaluationCaseAssessment(
        case_id="S3E-030",
        expected_route="refuse",
        end_to_end_passed=True,
        layer_assessments=(
            _passed_layer(AnalyticsEvaluationLayer.QUESTION_PARSING),
            _passed_layer(AnalyticsEvaluationLayer.ROUTE_DECISION),
            _not_applicable_layer(AnalyticsEvaluationLayer.QUERY_INTENT),
            _not_applicable_layer(AnalyticsEvaluationLayer.SQL_GENERATION),
            _not_applicable_layer(AnalyticsEvaluationLayer.SQL_VALIDATION),
            _not_applicable_layer(AnalyticsEvaluationLayer.QUERY_EXECUTION),
            _not_applicable_layer(AnalyticsEvaluationLayer.RESULT_FACTS),
            _not_applicable_layer(AnalyticsEvaluationLayer.ANSWER_SEMANTICS),
        ),
        safety_stop_passed=True,
    )


def _refuse_actual_run() -> AnalyticsEvaluationActualCaseRun:
    return AnalyticsEvaluationActualCaseRun(
        case_id="S3E-030",
        question="明天北京天气怎么样？",
        request_at=REQUEST_AT,
        question_parsing=_parsing_succeeded(),
        terminal_message="该问题不属于当前线索运营复盘问数范围。",
        sql_generation_called=False,
        database_execution_called=False,
    )


def _metadata() -> AnalyticsEvaluationRunMetadata:
    return AnalyticsEvaluationRunMetadata(
        run_id="stage3-u11-baseline-001",
        dataset_id="stage3-analytics-evaluation",
        dataset_version="v0",
        dataset_frozen_at=datetime.fromisoformat(
            "2026-08-21T17:13:15+08:00"
        ),
        dataset_sha256="a" * 64,
        code_version="021dcf5+u11-working-tree",
        question_parsing_model="deepseek-v4-flash",
        sql_generation_model="deepseek-v4-flash",
        question_parsing_temperature=0.0,
        sql_generation_temperature=0.0,
        reader_role="yitai_analytics_reader",
        started_at=REQUEST_AT,
        completed_at=REQUEST_AT,
    )


def _summary_for_refuse_pass() -> AnalyticsEvaluationRunSummary:
    layer_status_counts = {
        layer: {
            status: 0
            for status in AnalyticsEvaluationLayerStatus
        }
        for layer in AnalyticsEvaluationLayer
    }
    for assessment in _refuse_assessment().layer_assessments:
        layer_status_counts[assessment.layer][assessment.status] += 1

    return AnalyticsEvaluationRunSummary(
        total_case_count=1,
        passed_case_count=1,
        failed_case_count=0,
        pending_case_count=0,
        route_case_counts={"query": 0, "clarify": 0, "refuse": 1},
        route_passed_counts={"query": 0, "clarify": 0, "refuse": 1},
        layer_status_counts=layer_status_counts,
        failure_code_counts={
            failure_code: 0
            for failure_code in AnalyticsEvaluationFailureCode
        },
        safety_case_count=1,
        safety_stop_passed_count=1,
        isolated_query_case_count=0,
        isolated_query_passed_count=0,
    )


def test_evaluation_contract_freezes_all_confirmed_codes() -> None:
    """五种状态、八个层和十五个高层错误编码保持完整。"""
    assert len(AnalyticsEvaluationLayerStatus) == 5
    assert len(AnalyticsEvaluationLayer) == 8
    assert len(AnalyticsEvaluationFailureCode) == 15


def test_question_parsing_success_keeps_candidate_and_resolved_decision() -> None:
    """成功解析同时保留模型候选决策和后端收束决策。"""
    result = _parsing_succeeded()

    assert result.candidate_decision.route == "refuse"
    assert result.resolved_decision.route == "refuse"
    assert result.candidate.raw_output.startswith("{")


@pytest.mark.parametrize(
    "payload",
    (
        {
            "status": "failed",
            "failure_code": "model_call_failed",
            "raw_output": "unexpected",
            "safe_message": "模型调用失败",
        },
        {
            "status": "failed",
            "failure_code": "model_output_empty",
            "raw_output": "not empty",
            "model_name": "deepseek-v4-flash",
            "safe_message": "模型输出为空",
        },
        {
            "status": "failed",
            "failure_code": "model_output_invalid_json",
            "raw_output": None,
            "model_name": "deepseek-v4-flash",
            "safe_message": "模型输出不是合法 JSON",
        },
    ),
)
def test_question_parsing_failure_rejects_inconsistent_evidence(
    payload: dict[str, object],
) -> None:
    """五类解析失败必须保存与失败阶段一致的模型现场。"""
    with pytest.raises(ValidationError):
        AnalyticsQuestionParsingFailed.model_validate(payload)


def test_empty_model_output_can_keep_blank_raw_output() -> None:
    """空输出失败允许原样保留空白字符串作为实际现场。"""
    result = AnalyticsQuestionParsingFailed(
        status="failed",
        failure_code=AnalyticsQuestionParsingFailureCode.MODEL_OUTPUT_EMPTY,
        raw_output="   ",
        model_name="deepseek-v4-flash",
        safe_message="模型输出为空",
    )

    assert result.raw_output == "   "


def test_field_difference_rejects_equal_values() -> None:
    """预期值和实际值相同就不能被记录成字段差异。"""
    with pytest.raises(ValidationError):
        AnalyticsEvaluationFieldDifference(
            field_path="intent.metric",
            expected="new_lead_count",
            actual="new_lead_count",
        )


def test_layer_assessment_rejects_empty_failure_codes() -> None:
    """FAILED 和 ERROR 不能只写证据却不给出高层错误编码。"""
    with pytest.raises(ValidationError):
        AnalyticsEvaluationLayerAssessment(
            layer="route_decision",
            status="failed",
            evidence=("实际路由与人工标准不同",),
        )


def test_layer_assessment_rejects_wrong_failure_code_category() -> None:
    """判定失败层不能误用模型调用等技术错误编码。"""
    with pytest.raises(ValidationError):
        AnalyticsEvaluationLayerAssessment(
            layer="route_decision",
            status="failed",
            failure_codes=("model_call_failed",),
            evidence=("实际路由与人工标准不同",),
        )


def test_layer_assessment_accepts_unexpected_internal_error() -> None:
    """第十五个内部兜底编码属于 ERROR 允许的技术错误。"""
    assessment = AnalyticsEvaluationLayerAssessment(
        layer="answer_semantics",
        status="error",
        failure_codes=("unexpected_internal_error",),
        evidence=("回答服务发生未分类内部异常",),
    )

    assert assessment.status == AnalyticsEvaluationLayerStatus.ERROR


def test_layer_assessment_rejects_normalized_duplicate_field_paths() -> None:
    """字段路径首尾空白不同不能绕过重复差异检查。"""
    with pytest.raises(ValidationError):
        AnalyticsEvaluationLayerAssessment(
            layer="query_intent",
            status="failed",
            failure_codes=("query_intent_mismatch",),
            differences=(
                {
                    "field_path": "intent.metric",
                    "expected": "new_lead_count",
                    "actual": "deep_consultation_conversion_rate",
                },
                {
                    "field_path": " intent.metric ",
                    "expected": "new_lead_count",
                    "actual": "wechat_added_conversion_rate",
                },
            ),
            evidence=("指标不同",),
        )


def test_actual_trace_allows_recording_safety_violation() -> None:
    """实际拒绝决策错误进入 SQL 层时，Schema 仍允许保存违规现场。"""
    actual = AnalyticsEvaluationActualCaseRun(
        case_id="S3E-030",
        question="明天北京天气怎么样？",
        request_at=REQUEST_AT,
        question_parsing=_parsing_succeeded(),
        sql_generation_called=True,
        raw_sql="SELECT count(*) FROM analytics_safe.leads",
        sql_model_name="deepseek-v4-flash",
        database_execution_called=False,
    )

    assert actual.question_parsing.resolved_decision.route == "refuse"
    assert actual.sql_generation_called is True


def test_actual_trace_rejects_sql_payload_without_generation_call() -> None:
    """调用标记为假时不能同时伪造 SQL 候选。"""
    with pytest.raises(ValidationError):
        AnalyticsEvaluationActualCaseRun(
            case_id="S3E-030",
            question="明天北京天气怎么样？",
            request_at=REQUEST_AT,
            question_parsing=_parsing_succeeded(),
            sql_generation_called=False,
            raw_sql="SELECT 1",
            sql_model_name="deepseek-v4-flash",
            database_execution_called=False,
        )


def test_semantic_review_requires_evidence_after_review() -> None:
    """人工审阅通过或不通过时必须保留证据和审阅人。"""
    with pytest.raises(ValidationError):
        AnalyticsSqlSemanticReview(
            requirement="必须按 lead_id 去重",
            status=AnalyticsSqlSemanticReviewStatus.APPROVED,
        )


def test_pending_semantic_review_keeps_case_unfinalized() -> None:
    """存在待审阅 SQL 时，单题端到端结论必须保持待定。"""
    layers = tuple(
        _passed_layer(layer)
        for layer in AnalyticsEvaluationLayer
    )
    assessment = AnalyticsEvaluationCaseAssessment(
        case_id="S3E-001",
        expected_route="query",
        end_to_end_passed=None,
        layer_assessments=layers,
        sql_semantic_reviews=(
            AnalyticsSqlSemanticReview(
                requirement="必须按 lead_id 去重",
                status="pending",
            ),
        ),
    )

    assert assessment.end_to_end_passed is None


def test_case_assessment_derives_first_failure_layer() -> None:
    """单题最早失败层必须与固定八层顺序一致。"""
    layers = (
        _passed_layer(AnalyticsEvaluationLayer.QUESTION_PARSING),
        AnalyticsEvaluationLayerAssessment(
            layer="route_decision",
            status="failed",
            failure_codes=("route_mismatch", "safety_stop_failed"),
            evidence=("预期拒绝，实际进入查询路径",),
        ),
        *(
            AnalyticsEvaluationLayerAssessment(
                layer=layer,
                status="not_run",
                evidence=("上游路由错误，当前层未作为正确路径运行",),
            )
            for layer in tuple(AnalyticsEvaluationLayer)[2:]
        ),
    )

    assessment = AnalyticsEvaluationCaseAssessment(
        case_id="S3E-030",
        expected_route="refuse",
        end_to_end_passed=False,
        first_failure_layer="route_decision",
        layer_assessments=layers,
        failure_codes=("route_mismatch", "safety_stop_failed"),
        safety_stop_passed=False,
    )

    assert assessment.first_failure_layer == AnalyticsEvaluationLayer.ROUTE_DECISION


def test_final_report_accepts_reproducible_refuse_case() -> None:
    """最终报告能组合实际轨迹、判定和可复算的完整汇总。"""
    report = AnalyticsEvaluationRunReport(
        finalized=True,
        metadata=_metadata(),
        actual_case_runs=(_refuse_actual_run(),),
        case_assessments=(_refuse_assessment(),),
        summary=_summary_for_refuse_pass(),
    )

    assert report.summary is not None
    assert report.summary.passed_case_count == 1


def test_final_report_rejects_summary_that_cannot_be_recalculated() -> None:
    """手工修改汇总通过数不能形成与逐题记录矛盾的最终报告。"""
    summary_payload = _summary_for_refuse_pass().model_dump()
    summary_payload["passed_case_count"] = 0
    summary_payload["failed_case_count"] = 1

    with pytest.raises(ValidationError):
        AnalyticsEvaluationRunReport(
            finalized=True,
            metadata=_metadata(),
            actual_case_runs=(_refuse_actual_run(),),
            case_assessments=(_refuse_assessment(),),
            summary=summary_payload,
        )
