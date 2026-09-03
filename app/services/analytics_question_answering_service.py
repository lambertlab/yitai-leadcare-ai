"""编排自然语言解析、受控查询和公共智能问数响应。"""

from datetime import datetime

from openai import OpenAI

from app.core.model_reliability import (
    DEFAULT_MODEL_RETRY_POLICY,
    ModelRetryPolicy,
)
from app.schemas.analytics_answer import (
    AnalyticsAnswerFailed,
    AnalyticsAnswerFailureReasonCode,
)
from app.schemas.analytics_query import ClarifyDecision, RefuseDecision
from app.schemas.analytics_question_answering import (
    AnalyticsQuestionClarificationRequired,
    AnalyticsQuestionFailed,
    AnalyticsQuestionFailureReasonCode,
    AnalyticsQuestionRefused,
    AnalyticsQuestionResponse,
)
from app.schemas.analytics_question_parsing import AnalyticsQuestionParsingFailed
from app.schemas.analytics_sql_validation import SqlValidationAccepted
from app.services.analytics_answer_service import build_analytics_answer
from app.services.analytics_query_context_service import get_terminal_message
from app.services.analytics_query_execution_service import (
    SessionFactory,
    execute_validated_query,
)
from app.services.analytics_question_parsing_service import parse_analytics_question
from app.services.analytics_sql_generation_service import generate_sql_candidate
from app.services.analytics_sql_validation_service import validate_sql_candidate

ANALYTICS_QUESTION_FAILURE_MESSAGES: dict[
    AnalyticsQuestionFailureReasonCode,
    str,
] = {
    AnalyticsQuestionFailureReasonCode.SERVICE_UNAVAILABLE: (
        "智能问数服务暂时不可用，请稍后重试。"
    ),
    AnalyticsQuestionFailureReasonCode.QUESTION_PARSING_FAILED: (
        "系统暂时无法解析该问题，请稍后重试。"
    ),
    AnalyticsQuestionFailureReasonCode.SQL_GENERATION_FAILED: (
        "系统暂时无法生成查询，请稍后重试。"
    ),
    AnalyticsQuestionFailureReasonCode.SQL_VALIDATION_FAILED: (
        "系统未能生成符合安全规则的查询，请稍后重试或调整问题。"
    ),
    AnalyticsQuestionFailureReasonCode.QUERY_EXECUTION_FAILED: (
        "数据查询暂时未能完成，请稍后重试。"
    ),
    AnalyticsQuestionFailureReasonCode.ANSWER_BUILDING_FAILED: (
        "查询结果暂时无法形成安全回答，请稍后重试。"
    ),
}


def answer_analytics_question(
    *,
    question: str,
    request_at: datetime,
    client: OpenAI,
    model_name: str,
    session_factory: SessionFactory | None = None,
    retry_policy: ModelRetryPolicy = DEFAULT_MODEL_RETRY_POLICY,
) -> AnalyticsQuestionResponse:
    """按固定顺序运行智能问数链路，并只返回公共安全响应。"""
    try:
        parsing_result = parse_analytics_question(
            question=question,
            request_at=request_at,
            client=client,
            model_name=model_name,
            retry_policy=retry_policy,
        )
    except Exception:
        return build_analytics_question_failure_response(
            reason_code=AnalyticsQuestionFailureReasonCode.QUESTION_PARSING_FAILED,
            request_at=request_at,
        )

    if isinstance(parsing_result, AnalyticsQuestionParsingFailed):
        return build_analytics_question_failure_response(
            reason_code=AnalyticsQuestionFailureReasonCode.QUESTION_PARSING_FAILED,
            request_at=request_at,
        )

    resolved_decision = parsing_result.resolved_decision

    if isinstance(resolved_decision, ClarifyDecision):
        return AnalyticsQuestionClarificationRequired(
            status="clarification_required",
            request_at=request_at,
            reason_code=resolved_decision.reason_code,
            clarification_fields=tuple(
                resolved_decision.clarification_fields
            ),
            message=get_terminal_message(resolved_decision),
        )

    if isinstance(resolved_decision, RefuseDecision):
        return AnalyticsQuestionRefused(
            status="refused",
            request_at=request_at,
            reason_code=resolved_decision.reason_code,
            message=get_terminal_message(resolved_decision),
        )

    try:
        sql_candidate = generate_sql_candidate(
            intent=resolved_decision.intent,
            client=client,
            model_name=model_name,
            retry_policy=retry_policy,
        )
    except Exception:
        return build_analytics_question_failure_response(
            reason_code=AnalyticsQuestionFailureReasonCode.SQL_GENERATION_FAILED,
            request_at=request_at,
        )

    try:
        validation = validate_sql_candidate(
            raw_sql=sql_candidate.raw_sql,
        )
    except Exception:
        return build_analytics_question_failure_response(
            reason_code=AnalyticsQuestionFailureReasonCode.SQL_VALIDATION_FAILED,
            request_at=request_at,
        )

    if not isinstance(validation, SqlValidationAccepted):
        return build_analytics_question_failure_response(
            reason_code=AnalyticsQuestionFailureReasonCode.SQL_VALIDATION_FAILED,
            request_at=request_at,
        )

    try:
        execution = execute_validated_query(
            query=validation.query,
            session_factory=session_factory,
        )
    except Exception:
        return build_analytics_question_failure_response(
            reason_code=AnalyticsQuestionFailureReasonCode.QUERY_EXECUTION_FAILED,
            request_at=request_at,
        )

    try:
        answer = build_analytics_answer(
            intent=resolved_decision.intent,
            execution=execution,
            request_at=request_at,
        )
    except Exception:
        return build_analytics_question_failure_response(
            reason_code=AnalyticsQuestionFailureReasonCode.ANSWER_BUILDING_FAILED,
            request_at=request_at,
        )

    if isinstance(answer, AnalyticsAnswerFailed):
        if (
            answer.reason_code
            == AnalyticsAnswerFailureReasonCode.EXECUTION_FAILED
        ):
            return build_analytics_question_failure_response(
                reason_code=(
                    AnalyticsQuestionFailureReasonCode.QUERY_EXECUTION_FAILED
                ),
                request_at=request_at,
            )
        return build_analytics_question_failure_response(
            reason_code=(
                AnalyticsQuestionFailureReasonCode.ANSWER_BUILDING_FAILED
            ),
            request_at=request_at,
        )

    return answer


def build_analytics_question_failure_response(
    reason_code: AnalyticsQuestionFailureReasonCode,
    request_at: datetime,
) -> AnalyticsQuestionFailed:
    """按公共失败编码生成不泄露内部现场的固定响应。"""
    return AnalyticsQuestionFailed(
        status="failed",
        request_at=request_at,
        reason_code=reason_code,
        message=ANALYTICS_QUESTION_FAILURE_MESSAGES[reason_code],
    )
