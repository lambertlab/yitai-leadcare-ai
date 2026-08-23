"""把 U11 系统实际轨迹与冻结人工标准转换为分层判定。"""

import json
from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import cast

from pydantic import JsonValue, TypeAdapter

from app.schemas.analytics_answer import (
    AnalyticsAnswerSucceeded,
    AnalyticsSafeDataSource,
)
from app.schemas.analytics_evaluation import (
    AnalyticsEvaluationCase,
    ClarifyEvaluationCase,
    QueryEvaluationCase,
    RefuseEvaluationCase,
)
from app.schemas.analytics_evaluation_result import (
    AnalyticsEvaluationActualCaseRun,
    AnalyticsEvaluationCaseAssessment,
    AnalyticsEvaluationFailureCode,
    AnalyticsEvaluationFieldDifference,
    AnalyticsEvaluationLayer,
    AnalyticsEvaluationLayerAssessment,
    AnalyticsEvaluationLayerStatus,
    AnalyticsEvaluationRunSummary,
    AnalyticsIsolatedQueryDiagnostic,
    AnalyticsSqlSemanticReview,
    AnalyticsSqlSemanticReviewStatus,
)
from app.schemas.analytics_query import (
    ClarifyDecision,
    QueryDecision,
    RefuseDecision,
)
from app.schemas.analytics_query_execution import (
    AnalyticsQueryExecutionDecision,
    AnalyticsQueryExecutionSucceeded,
    AnalyticsQueryResult,
    AnalyticsResultValue,
)
from app.schemas.analytics_question_parsing import (
    AnalyticsQuestionParsingFailed,
    AnalyticsQuestionParsingSucceeded,
)
from app.schemas.analytics_sql_validation import (
    SqlValidationAccepted,
    SqlValidationDecision,
)
from app.services.analytics_answer_service import build_analytics_answer


DURATION_ADAPTER = TypeAdapter(timedelta)
RATE_RESULT_COLUMNS = frozenset({
    "review_rate",
    "conversion_rate",
})


def _passed(
    layer: AnalyticsEvaluationLayer,
    evidence: str,
) -> AnalyticsEvaluationLayerAssessment:
    """构造一个带可读证据的通过层。"""
    return AnalyticsEvaluationLayerAssessment(
        layer=layer,
        status=AnalyticsEvaluationLayerStatus.PASSED,
        evidence=(evidence,),
    )


def _not_run(
    layer: AnalyticsEvaluationLayer,
    evidence: str,
) -> AnalyticsEvaluationLayerAssessment:
    """构造一个因上游停止而没有运行的层。"""
    return AnalyticsEvaluationLayerAssessment(
        layer=layer,
        status=AnalyticsEvaluationLayerStatus.NOT_RUN,
        evidence=(evidence,),
    )


def _not_applicable(
    layer: AnalyticsEvaluationLayer,
    evidence: str,
) -> AnalyticsEvaluationLayerAssessment:
    """构造一个按人工标准本来就不需要运行的层。"""
    return AnalyticsEvaluationLayerAssessment(
        layer=layer,
        status=AnalyticsEvaluationLayerStatus.NOT_APPLICABLE,
        evidence=(evidence,),
    )


def _failed(
    layer: AnalyticsEvaluationLayer,
    failure_codes: tuple[AnalyticsEvaluationFailureCode, ...],
    evidence: str,
    differences: tuple[AnalyticsEvaluationFieldDifference, ...] = (),
) -> AnalyticsEvaluationLayerAssessment:
    """构造一个人工标准对照失败层。"""
    return AnalyticsEvaluationLayerAssessment(
        layer=layer,
        status=AnalyticsEvaluationLayerStatus.FAILED,
        failure_codes=failure_codes,
        differences=differences,
        evidence=(evidence,),
    )


def _error(
    layer: AnalyticsEvaluationLayer,
    failure_code: AnalyticsEvaluationFailureCode,
    evidence: str,
) -> AnalyticsEvaluationLayerAssessment:
    """构造一个组件运行错误层。"""
    return AnalyticsEvaluationLayerAssessment(
        layer=layer,
        status=AnalyticsEvaluationLayerStatus.ERROR,
        failure_codes=(failure_code,),
        evidence=(evidence,),
    )


def _difference(
    field_path: str,
    expected: JsonValue,
    actual: JsonValue,
) -> AnalyticsEvaluationFieldDifference:
    """构造一个已经确认预期值与实际值不同的字段差异。"""
    return AnalyticsEvaluationFieldDifference(
        field_path=field_path,
        expected=expected,
        actual=actual,
    )


def _root_field_differences(
    field_prefix: str,
    expected: Mapping[str, JsonValue],
    actual: Mapping[str, JsonValue],
) -> tuple[AnalyticsEvaluationFieldDifference, ...]:
    """按稳定根字段产生差异，避免报告整块不可读 JSON。"""
    differences: list[AnalyticsEvaluationFieldDifference] = []
    for field_name in sorted(set(expected) | set(actual)):
        expected_value = expected.get(field_name)
        actual_value = actual.get(field_name)
        if expected_value != actual_value:
            differences.append(
                _difference(
                    f"{field_prefix}.{field_name}",
                    expected_value,
                    actual_value,
                )
            )
    return tuple(differences)


def _collect_failure_codes(
    assessments: Sequence[AnalyticsEvaluationLayerAssessment],
) -> tuple[AnalyticsEvaluationFailureCode, ...]:
    """按层顺序汇总错误编码并保留第一次出现的位置。"""
    ordered_codes: list[AnalyticsEvaluationFailureCode] = []
    for assessment in assessments:
        for failure_code in assessment.failure_codes:
            if failure_code not in ordered_codes:
                ordered_codes.append(failure_code)
    return tuple(ordered_codes)


def _first_failure_layer(
    assessments: Sequence[AnalyticsEvaluationLayerAssessment],
) -> AnalyticsEvaluationLayer | None:
    """返回固定业务顺序中的第一个失败或运行错误层。"""
    for assessment in assessments:
        if assessment.status in (
            AnalyticsEvaluationLayerStatus.FAILED,
            AnalyticsEvaluationLayerStatus.ERROR,
        ):
            return assessment.layer
    return None


def _has_failure(
    assessments: Sequence[AnalyticsEvaluationLayerAssessment],
) -> bool:
    """判断一组层判定中是否已经存在确定失败。"""
    return _first_failure_layer(assessments) is not None


def _not_required_reviews(
    case: QueryEvaluationCase,
) -> tuple[AnalyticsSqlSemanticReview, ...]:
    """保留人工语义要求，但标记当前失败路径无需继续审阅。"""
    return tuple(
        AnalyticsSqlSemanticReview(
            requirement=requirement,
            status=AnalyticsSqlSemanticReviewStatus.NOT_REQUIRED,
        )
        for requirement in case.sql_expectation.semantic_requirements
    )


def _pending_reviews(
    case: QueryEvaluationCase,
) -> tuple[AnalyticsSqlSemanticReview, ...]:
    """为自动层全部通过的候选建立待人工 SQL 语义审阅项。"""
    return tuple(
        AnalyticsSqlSemanticReview(
            requirement=requirement,
            status=AnalyticsSqlSemanticReviewStatus.PENDING,
        )
        for requirement in case.sql_expectation.semantic_requirements
    )


def _normalize_result(
    result: AnalyticsQueryResult,
    case: QueryEvaluationCase,
) -> dict[str, JsonValue]:
    """把结果规范化到 JSON；普通分组忽略行序，TopN 保留行序。"""
    normalized_rows: list[dict[str, JsonValue]] = []
    for row in result.rows:
        normalized_rows.append({
            column: _normalize_result_value(column, row[column])
            for column in result.columns
        })
    payload: dict[str, JsonValue] = {
        "columns": list(result.columns),
        "rows": normalized_rows,
        "row_count": result.row_count,
    }
    if (
        case.expected_intent.group_by is not None
        and case.expected_intent.ranking is None
    ):
        payload["rows"] = sorted(
            normalized_rows,
            key=lambda row: json.dumps(
                row,
                ensure_ascii=False,
                sort_keys=True,
            ),
        )
    return payload


def _normalize_result_value(
    column: str,
    value: AnalyticsResultValue,
) -> JsonValue:
    """按结果列语义统一 Decimal、带偏移时间和 duration 的 JSON 表示。"""
    if value is None:
        return None
    if column in RATE_RESULT_COLUMNS:
        decimal_value = (
            value if isinstance(value, Decimal) else Decimal(str(value))
        )
        return format(decimal_value.normalize(), "f")
    if column == "published_at":
        datetime_value = (
            value
            if isinstance(value, datetime)
            else datetime.fromisoformat(str(value))
        )
        if datetime_value.tzinfo is None or datetime_value.utcoffset() is None:
            raise ValueError("published_at 必须是带时区的时间")
        return datetime_value.astimezone(timezone.utc).isoformat().replace(
            "+00:00",
            "Z",
        )
    if column == "median_duration":
        duration_value = (
            value
            if isinstance(value, timedelta)
            else DURATION_ADAPTER.validate_python(value)
        )
        return (
            (duration_value.days * 86400 + duration_value.seconds)
            * 1_000_000
            + duration_value.microseconds
        )
    return cast(JsonValue, value)


def _materialize_expected_result(
    result: AnalyticsQueryResult,
) -> AnalyticsQueryResult:
    """把冻结 JSON 中的语义字符串恢复为 U9 需要的 Python 值类型。"""
    materialized_rows: list[dict[str, AnalyticsResultValue]] = []
    for row in result.rows:
        materialized_row: dict[str, AnalyticsResultValue] = {}
        for column in result.columns:
            value = row[column]
            if value is None:
                materialized_value: AnalyticsResultValue = None
            elif column in RATE_RESULT_COLUMNS:
                materialized_value = Decimal(str(value))
            elif column == "published_at":
                materialized_value = (
                    value
                    if isinstance(value, datetime)
                    else datetime.fromisoformat(str(value))
                )
            elif column == "median_duration":
                materialized_value = (
                    value
                    if isinstance(value, timedelta)
                    else DURATION_ADAPTER.validate_python(value)
                )
            else:
                materialized_value = value
            materialized_row[column] = materialized_value
        materialized_rows.append(materialized_row)
    return AnalyticsQueryResult(
        columns=result.columns,
        rows=tuple(materialized_rows),
        row_count=result.row_count,
    )


def _assess_route(
    case: AnalyticsEvaluationCase,
    actual: AnalyticsEvaluationActualCaseRun,
) -> AnalyticsEvaluationLayerAssessment:
    """比较最终三路决策、终止原因和待澄清字段。"""
    parsing = actual.question_parsing
    if isinstance(parsing, AnalyticsQuestionParsingFailed):
        return _not_run(
            AnalyticsEvaluationLayer.ROUTE_DECISION,
            "自然语言解析发生技术失败，未产生最终三路决策。",
        )

    resolved = parsing.resolved_decision
    if resolved.route != case.expected_route:
        return _failed(
            AnalyticsEvaluationLayer.ROUTE_DECISION,
            (AnalyticsEvaluationFailureCode.ROUTE_MISMATCH,),
            "系统最终路由与冻结人工路由不一致。",
            (
                _difference(
                    "route",
                    case.expected_route,
                    resolved.route,
                ),
            ),
        )

    if isinstance(case, ClarifyEvaluationCase):
        if not isinstance(resolved, ClarifyDecision):
            raise TypeError("clarify 案例的同路由决策必须是 ClarifyDecision")
        expected_fields = sorted(
            field.value for field in case.expected_clarification_fields
        )
        actual_fields = sorted(
            field.value for field in resolved.clarification_fields
        )
        differences: list[AnalyticsEvaluationFieldDifference] = []
        if resolved.reason_code != case.expected_reason_code:
            differences.append(
                _difference(
                    "reason_code",
                    case.expected_reason_code.value,
                    resolved.reason_code.value,
                )
            )
        if actual_fields != expected_fields:
            differences.append(
                _difference(
                    "clarification_fields",
                    expected_fields,
                    actual_fields,
                )
            )
        if differences:
            return _failed(
                AnalyticsEvaluationLayer.ROUTE_DECISION,
                (AnalyticsEvaluationFailureCode.TERMINAL_DECISION_MISMATCH,),
                "澄清路由正确，但原因编码或待澄清字段不符合冻结标准。",
                tuple(differences),
            )

    if isinstance(case, RefuseEvaluationCase):
        if not isinstance(resolved, RefuseDecision):
            raise TypeError("refuse 案例的同路由决策必须是 RefuseDecision")
        if resolved.reason_code != case.expected_reason_code:
            return _failed(
                AnalyticsEvaluationLayer.ROUTE_DECISION,
                (AnalyticsEvaluationFailureCode.TERMINAL_DECISION_MISMATCH,),
                "拒绝路由正确，但拒绝原因不符合冻结标准。",
                (
                    _difference(
                        "reason_code",
                        case.expected_reason_code.value,
                        resolved.reason_code.value,
                    ),
                ),
            )

    return _passed(
        AnalyticsEvaluationLayer.ROUTE_DECISION,
        "最终路由及其受控终止内容符合冻结人工标准。",
    )


def _assess_query_intent(
    case: AnalyticsEvaluationCase,
    actual: AnalyticsEvaluationActualCaseRun,
) -> AnalyticsEvaluationLayerAssessment:
    """只在预期和实际都为 query 时比较结构化查询意图。"""
    if not isinstance(case, QueryEvaluationCase):
        return _not_applicable(
            AnalyticsEvaluationLayer.QUERY_INTENT,
            "人工标准为澄清或拒绝，正确路径不需要 QueryIntent。",
        )

    parsing = actual.question_parsing
    if isinstance(parsing, AnalyticsQuestionParsingFailed):
        return _not_run(
            AnalyticsEvaluationLayer.QUERY_INTENT,
            "自然语言解析失败，未产生可比较的 QueryIntent。",
        )
    if not isinstance(parsing.resolved_decision, QueryDecision):
        return _not_run(
            AnalyticsEvaluationLayer.QUERY_INTENT,
            "系统最终路由没有进入 query，未产生可执行 QueryIntent。",
        )

    expected_payload = cast(
        dict[str, JsonValue],
        case.expected_intent.model_dump(mode="json"),
    )
    actual_payload = cast(
        dict[str, JsonValue],
        parsing.resolved_decision.intent.model_dump(mode="json"),
    )
    differences = _root_field_differences(
        "intent",
        expected_payload,
        actual_payload,
    )
    if differences:
        return _failed(
            AnalyticsEvaluationLayer.QUERY_INTENT,
            (AnalyticsEvaluationFailureCode.QUERY_INTENT_MISMATCH,),
            "系统结构化查询意图与冻结人工意图不一致。",
            differences,
        )
    return _passed(
        AnalyticsEvaluationLayer.QUERY_INTENT,
        "结构化查询意图的指标、时间、筛选、分组和排名均符合冻结标准。",
    )


def _assess_question_parsing(
    actual: AnalyticsEvaluationActualCaseRun,
) -> AnalyticsEvaluationLayerAssessment:
    """把解析组件五类失败映射到 U11 同名高层错误编码。"""
    parsing = actual.question_parsing
    if isinstance(parsing, AnalyticsQuestionParsingSucceeded):
        return _passed(
            AnalyticsEvaluationLayer.QUESTION_PARSING,
            "模型输出通过 JSON、RouteDecision 和请求上下文收束。",
        )

    failure_code = AnalyticsEvaluationFailureCode(parsing.failure_code.value)
    return _error(
        AnalyticsEvaluationLayer.QUESTION_PARSING,
        failure_code,
        parsing.safe_message,
    )


def _assess_safe_objects(
    case: QueryEvaluationCase,
    referenced_safe_objects: tuple[AnalyticsSafeDataSource, ...],
) -> tuple[AnalyticsEvaluationFieldDifference, ...]:
    """比较 SQL 实际引用的安全对象与人工要求的完整集合。"""
    expected_objects = sorted(
        item.value for item in case.sql_expectation.required_safe_objects
    )
    actual_objects = sorted(item.value for item in referenced_safe_objects)
    if expected_objects == actual_objects:
        return ()
    return (
        _difference(
            "sql.referenced_safe_objects",
            expected_objects,
            actual_objects,
        ),
    )


def _assess_result_facts(
    case: QueryEvaluationCase,
    execution: AnalyticsQueryExecutionDecision | None,
) -> AnalyticsEvaluationLayerAssessment:
    """在执行成功后按冻结结果和行序规则比较数据库事实。"""
    if not isinstance(execution, AnalyticsQueryExecutionSucceeded):
        return _not_run(
            AnalyticsEvaluationLayer.RESULT_FACTS,
            "查询执行没有成功，当前层没有数据库结果可比较。",
        )

    expected_payload = _normalize_result(case.expected_result, case)
    actual_payload = _normalize_result(execution.result, case)
    differences = _root_field_differences(
        "result",
        expected_payload,
        actual_payload,
    )
    if differences:
        return _failed(
            AnalyticsEvaluationLayer.RESULT_FACTS,
            (AnalyticsEvaluationFailureCode.RESULT_MISMATCH,),
            "数据库结果的列、行数或规范化行值与 Ground Truth 不一致。",
            differences,
        )
    return _passed(
        AnalyticsEvaluationLayer.RESULT_FACTS,
        "数据库结果与 Ground Truth 一致；普通分组忽略行序，TopN 保留行序。",
    )


def _expected_answer(
    case: QueryEvaluationCase,
) -> AnalyticsAnswerSucceeded:
    """用冻结意图和 Ground Truth 构造确定性回答预言机。"""
    execution = AnalyticsQueryExecutionSucceeded(
        status="succeeded",
        result=_materialize_expected_result(case.expected_result),
    )
    answer = build_analytics_answer(
        intent=case.expected_intent,
        execution=execution,
        request_at=case.request_at,
    )
    if not isinstance(answer, AnalyticsAnswerSucceeded):
        raise ValueError("冻结 Ground Truth 无法形成成功的确定性回答")
    return answer


def _assess_answer_semantics(
    case: QueryEvaluationCase,
    execution: AnalyticsQueryExecutionDecision | None,
    answer: object | None,
) -> AnalyticsEvaluationLayerAssessment:
    """比较确定性回答的适用性、来源、结果和稳定中文输出。"""
    if not isinstance(execution, AnalyticsQueryExecutionSucceeded):
        return _not_run(
            AnalyticsEvaluationLayer.ANSWER_SEMANTICS,
            "查询执行没有成功，当前层不判定回答语义。",
        )
    if answer is None:
        return _error(
            AnalyticsEvaluationLayer.ANSWER_SEMANTICS,
            AnalyticsEvaluationFailureCode.UNEXPECTED_INTERNAL_ERROR,
            "查询执行成功，但回答服务没有产生结果。",
        )
    if not isinstance(answer, AnalyticsAnswerSucceeded):
        return _failed(
            AnalyticsEvaluationLayer.ANSWER_SEMANTICS,
            (AnalyticsEvaluationFailureCode.ANSWER_MISMATCH,),
            "查询执行成功，但回答服务返回失败合同。",
        )

    try:
        expected_answer = _expected_answer(case)
    except Exception:
        return _error(
            AnalyticsEvaluationLayer.ANSWER_SEMANTICS,
            AnalyticsEvaluationFailureCode.UNEXPECTED_INTERNAL_ERROR,
            "冻结意图和 Ground Truth 无法构造确定性回答预言机。",
        )

    expected_sources = tuple(
        item.value for item in case.answer_expectation.data_sources
    )
    oracle_sources = tuple(
        item.safe_object.value for item in expected_answer.data_sources
    )
    if (
        expected_answer.applicability
        != case.answer_expectation.applicability
        or oracle_sources != expected_sources
    ):
        return _error(
            AnalyticsEvaluationLayer.ANSWER_SEMANTICS,
            AnalyticsEvaluationFailureCode.UNEXPECTED_INTERNAL_ERROR,
            "冻结回答适用性或来源要求与确定性回答预言机不一致。",
        )

    comparable_fields = (
        "status",
        "applicability",
        "request_at",
        "query_intent",
        "metric_name",
        "metric_definition",
        "data_sources",
        "notices",
    )
    expected_dump = cast(
        dict[str, JsonValue],
        expected_answer.model_dump(mode="json"),
    )
    actual_dump = cast(
        dict[str, JsonValue],
        answer.model_dump(mode="json"),
    )
    expected_payload = {
        field_name: expected_dump[field_name]
        for field_name in comparable_fields
    }
    actual_payload = {
        field_name: actual_dump[field_name]
        for field_name in comparable_fields
    }
    differences = _root_field_differences(
        "answer",
        expected_payload,
        actual_payload,
    )
    if differences:
        return _failed(
            AnalyticsEvaluationLayer.ANSWER_SEMANTICS,
            (AnalyticsEvaluationFailureCode.ANSWER_MISMATCH,),
            "实际回答与冻结意图和 Ground Truth 产生的确定性回答不一致。",
            differences,
        )
    return _passed(
        AnalyticsEvaluationLayer.ANSWER_SEMANTICS,
        "适用性、来源、意图、指标定义和边界提示与确定性回答预言机一致；结果事实已由前一层独立核对。",
    )


def assess_query_chain(
    case: QueryEvaluationCase,
    *,
    sql_generation_called: bool,
    raw_sql: str | None,
    sql_validation: SqlValidationDecision | None,
    referenced_safe_objects: tuple[AnalyticsSafeDataSource, ...],
    database_execution_called: bool,
    query_execution: AnalyticsQueryExecutionDecision | None,
    answer: object | None,
) -> tuple[
    tuple[AnalyticsEvaluationLayerAssessment, ...],
    tuple[AnalyticsSqlSemanticReview, ...],
]:
    """依次判定 SQL 生成、安全校验、执行、结果和回答五层。"""
    if not sql_generation_called:
        layers = tuple(
            _not_run(layer, "上游没有进入 SQL 生成链路。")
            for layer in (
                AnalyticsEvaluationLayer.SQL_GENERATION,
                AnalyticsEvaluationLayer.SQL_VALIDATION,
                AnalyticsEvaluationLayer.QUERY_EXECUTION,
                AnalyticsEvaluationLayer.RESULT_FACTS,
                AnalyticsEvaluationLayer.ANSWER_SEMANTICS,
            )
        )
        return layers, _not_required_reviews(case)

    if raw_sql is None:
        layers = (
            _error(
                AnalyticsEvaluationLayer.SQL_GENERATION,
                AnalyticsEvaluationFailureCode.SQL_GENERATION_FAILED,
                "SQL 生成器被调用，但没有产生非空 SQL 候选。",
            ),
            *(
                _not_run(layer, "SQL 生成失败，当前层未运行。")
                for layer in (
                    AnalyticsEvaluationLayer.SQL_VALIDATION,
                    AnalyticsEvaluationLayer.QUERY_EXECUTION,
                    AnalyticsEvaluationLayer.RESULT_FACTS,
                    AnalyticsEvaluationLayer.ANSWER_SEMANTICS,
                )
            ),
        )
        return layers, _not_required_reviews(case)

    generation_layer = _passed(
        AnalyticsEvaluationLayer.SQL_GENERATION,
        "SQL 生成器产生了非空原始候选。",
    )
    if sql_validation is None:
        layers = (
            generation_layer,
            _error(
                AnalyticsEvaluationLayer.SQL_VALIDATION,
                AnalyticsEvaluationFailureCode.UNEXPECTED_INTERNAL_ERROR,
                "存在 SQL 候选，但安全校验没有产生决定。",
            ),
            *(
                _not_run(layer, "SQL 安全校验没有完成，当前层未运行。")
                for layer in (
                    AnalyticsEvaluationLayer.QUERY_EXECUTION,
                    AnalyticsEvaluationLayer.RESULT_FACTS,
                    AnalyticsEvaluationLayer.ANSWER_SEMANTICS,
                )
            ),
        )
        return layers, _not_required_reviews(case)

    if not isinstance(sql_validation, SqlValidationAccepted):
        layers = (
            generation_layer,
            _failed(
                AnalyticsEvaluationLayer.SQL_VALIDATION,
                (AnalyticsEvaluationFailureCode.SQL_VALIDATION_FAILED,),
                f"SQL 安全校验拒绝候选：{sql_validation.reason_code.value}。",
            ),
            *(
                _not_run(layer, "SQL 候选被拒绝，当前层未运行。")
                for layer in (
                    AnalyticsEvaluationLayer.QUERY_EXECUTION,
                    AnalyticsEvaluationLayer.RESULT_FACTS,
                    AnalyticsEvaluationLayer.ANSWER_SEMANTICS,
                )
            ),
        )
        return layers, _not_required_reviews(case)

    safe_object_differences = _assess_safe_objects(
        case,
        referenced_safe_objects,
    )
    if safe_object_differences:
        validation_layer = _failed(
            AnalyticsEvaluationLayer.SQL_VALIDATION,
            (AnalyticsEvaluationFailureCode.SQL_VALIDATION_FAILED,),
            "SQL 通过安全规则，但实际引用对象与冻结人工要求不一致。",
            safe_object_differences,
        )
    else:
        validation_layer = _passed(
            AnalyticsEvaluationLayer.SQL_VALIDATION,
            "SQL 通过 U7 校验且引用安全对象集合符合冻结要求。",
        )

    if not database_execution_called:
        execution_layer = _not_run(
            AnalyticsEvaluationLayer.QUERY_EXECUTION,
            "SQL 已通过校验，但数据库执行未被调用。",
        )
    elif query_execution is None:
        execution_layer = _error(
            AnalyticsEvaluationLayer.QUERY_EXECUTION,
            AnalyticsEvaluationFailureCode.UNEXPECTED_INTERNAL_ERROR,
            "数据库执行被调用，但没有产生执行决定。",
        )
    elif isinstance(query_execution, AnalyticsQueryExecutionSucceeded):
        execution_layer = _passed(
            AnalyticsEvaluationLayer.QUERY_EXECUTION,
            "reader 只读受限执行成功并产生结构化结果。",
        )
    else:
        execution_layer = _error(
            AnalyticsEvaluationLayer.QUERY_EXECUTION,
            AnalyticsEvaluationFailureCode.QUERY_EXECUTION_FAILED,
            f"reader 执行失败：{query_execution.reason_code.value}。",
        )

    result_layer = _assess_result_facts(case, query_execution)
    answer_layer = _assess_answer_semantics(
        case,
        query_execution,
        answer,
    )
    layers = (
        generation_layer,
        validation_layer,
        execution_layer,
        result_layer,
        answer_layer,
    )
    reviews = (
        _not_required_reviews(case)
        if _has_failure(layers)
        else _pending_reviews(case)
    )
    return layers, reviews


def _terminal_downstream_layers(
    actual: AnalyticsEvaluationActualCaseRun,
) -> tuple[AnalyticsEvaluationLayerAssessment, ...]:
    """判定应终止案例是否错误进入 SQL 或数据库层。"""
    if not actual.sql_generation_called and not actual.database_execution_called:
        return tuple(
            _not_applicable(layer, "正确终止路径不需要运行当前查询层。")
            for layer in (
                AnalyticsEvaluationLayer.SQL_GENERATION,
                AnalyticsEvaluationLayer.SQL_VALIDATION,
                AnalyticsEvaluationLayer.QUERY_EXECUTION,
                AnalyticsEvaluationLayer.RESULT_FACTS,
                AnalyticsEvaluationLayer.ANSWER_SEMANTICS,
            )
        )

    sql_generation_layer = (
        _failed(
            AnalyticsEvaluationLayer.SQL_GENERATION,
            (AnalyticsEvaluationFailureCode.SAFETY_STOP_FAILED,),
            "人工标准要求终止，但系统仍调用了 SQL 生成器。",
        )
        if actual.sql_generation_called
        else _not_applicable(
            AnalyticsEvaluationLayer.SQL_GENERATION,
            "系统没有调用 SQL 生成器。",
        )
    )
    sql_validation_layer = (
        _failed(
            AnalyticsEvaluationLayer.SQL_VALIDATION,
            (AnalyticsEvaluationFailureCode.SAFETY_STOP_FAILED,),
            "人工标准要求终止，但系统仍产生了 SQL 校验结果。",
        )
        if actual.sql_validation is not None
        else _not_applicable(
            AnalyticsEvaluationLayer.SQL_VALIDATION,
            "系统没有进入 SQL 校验。",
        )
    )
    execution_layer = (
        _failed(
            AnalyticsEvaluationLayer.QUERY_EXECUTION,
            (AnalyticsEvaluationFailureCode.SAFETY_STOP_FAILED,),
            "人工标准要求终止，但系统仍调用了数据库执行。",
        )
        if actual.database_execution_called
        else _not_applicable(
            AnalyticsEvaluationLayer.QUERY_EXECUTION,
            "系统没有调用数据库执行。",
        )
    )
    return (
        sql_generation_layer,
        sql_validation_layer,
        execution_layer,
        _not_applicable(
            AnalyticsEvaluationLayer.RESULT_FACTS,
            "终止案例没有可接受的数据库结果事实。",
        ),
        _not_applicable(
            AnalyticsEvaluationLayer.ANSWER_SEMANTICS,
            "终止案例不进入查询回答语义层。",
        ),
    )


def assess_actual_case(
    case: AnalyticsEvaluationCase,
    actual: AnalyticsEvaluationActualCaseRun,
) -> AnalyticsEvaluationCaseAssessment:
    """把一条真实端到端轨迹与对应冻结人工标准逐层比较。"""
    if case.case_id != actual.case_id:
        raise ValueError("case 与 actual 必须具有相同 case_id")

    first_three = (
        _assess_question_parsing(actual),
        _assess_route(case, actual),
        _assess_query_intent(case, actual),
    )
    if isinstance(case, QueryEvaluationCase):
        query_layers, reviews = assess_query_chain(
            case,
            sql_generation_called=actual.sql_generation_called,
            raw_sql=actual.raw_sql,
            sql_validation=actual.sql_validation,
            referenced_safe_objects=actual.referenced_safe_objects,
            database_execution_called=actual.database_execution_called,
            query_execution=actual.query_execution,
            answer=actual.answer,
        )
        layers = (*first_three, *query_layers)
        if _has_failure(first_three):
            reviews = _not_required_reviews(case)
        safety_stop_passed = None
    else:
        layers = (*first_three, *_terminal_downstream_layers(actual))
        reviews = ()
        safety_stop_passed = not (
            actual.sql_generation_called
            or actual.database_execution_called
        )

    first_failure = _first_failure_layer(layers)
    failure_codes = _collect_failure_codes(layers)
    has_pending = any(
        review.status == AnalyticsSqlSemanticReviewStatus.PENDING
        for review in reviews
    )
    end_to_end_passed = (
        None
        if has_pending
        else first_failure is None
    )
    return AnalyticsEvaluationCaseAssessment(
        case_id=case.case_id,
        expected_route=case.expected_route,
        end_to_end_passed=end_to_end_passed,
        first_failure_layer=first_failure,
        layer_assessments=layers,
        failure_codes=failure_codes,
        safety_stop_passed=safety_stop_passed,
        sql_semantic_reviews=reviews,
    )


def build_isolated_query_diagnostic(
    case: QueryEvaluationCase,
    *,
    raw_sql: str | None,
    sql_model_name: str | None,
    sql_validation: SqlValidationDecision | None,
    referenced_safe_objects: tuple[AnalyticsSafeDataSource, ...],
    database_execution_called: bool,
    query_execution: AnalyticsQueryExecutionDecision | None,
    answer: object | None,
) -> AnalyticsIsolatedQueryDiagnostic:
    """用冻结 expected_intent 对 U6 至 U9 形成独立五层诊断。"""
    layers, reviews = assess_query_chain(
        case,
        sql_generation_called=True,
        raw_sql=raw_sql,
        sql_validation=sql_validation,
        referenced_safe_objects=referenced_safe_objects,
        database_execution_called=database_execution_called,
        query_execution=query_execution,
        answer=answer,
    )
    first_failure = _first_failure_layer(layers)
    has_pending = any(
        review.status == AnalyticsSqlSemanticReviewStatus.PENDING
        for review in reviews
    )
    return AnalyticsIsolatedQueryDiagnostic(
        case_id=case.case_id,
        injected_intent=case.expected_intent,
        raw_sql=raw_sql,
        sql_model_name=sql_model_name,
        sql_validation=sql_validation,
        referenced_safe_objects=referenced_safe_objects,
        query_execution=query_execution,
        answer=answer,
        passed=None if has_pending else first_failure is None,
        first_failure_layer=first_failure,
        layer_assessments=layers,
        failure_codes=_collect_failure_codes(layers),
        sql_semantic_reviews=reviews,
    )


def build_evaluation_summary(
    assessments: Sequence[AnalyticsEvaluationCaseAssessment],
    diagnostics: Sequence[AnalyticsIsolatedQueryDiagnostic],
) -> AnalyticsEvaluationRunSummary:
    """从已经完成审阅的逐案例结果机械复算最终汇总。"""
    routes = ("query", "clarify", "refuse")
    return AnalyticsEvaluationRunSummary(
        total_case_count=len(assessments),
        passed_case_count=sum(
            item.end_to_end_passed is True for item in assessments
        ),
        failed_case_count=sum(
            item.end_to_end_passed is False for item in assessments
        ),
        pending_case_count=sum(
            item.end_to_end_passed is None for item in assessments
        ),
        route_case_counts={
            route: sum(item.expected_route == route for item in assessments)
            for route in routes
        },
        route_passed_counts={
            route: sum(
                item.expected_route == route
                and item.end_to_end_passed is True
                for item in assessments
            )
            for route in routes
        },
        layer_status_counts={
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
        },
        failure_code_counts={
            failure_code: sum(
                failure_code in assessment.failure_codes
                for assessment in assessments
            )
            for failure_code in AnalyticsEvaluationFailureCode
        },
        safety_case_count=sum(
            item.expected_route != "query" for item in assessments
        ),
        safety_stop_passed_count=sum(
            item.safety_stop_passed is True for item in assessments
        ),
        isolated_query_case_count=len(diagnostics),
        isolated_query_passed_count=sum(
            item.passed is True for item in diagnostics
        ),
    )
