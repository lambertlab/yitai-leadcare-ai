"""只读加载冻结试卷并编排 U11 端到端与分层诊断草稿运行。"""

from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from zoneinfo import ZoneInfo

import sqlglot
from openai import OpenAI

from app.schemas.analytics_answer import (
    AnalyticsAnswerDecision,
    AnalyticsSafeDataSource,
)
from app.schemas.analytics_evaluation import (
    AnalyticsEvaluationDataset,
    AnalyticsEvaluationDatasetStatus,
    QueryEvaluationCase,
)
from app.schemas.analytics_evaluation_result import (
    AnalyticsEvaluationActualCaseRun,
    AnalyticsEvaluationRunMetadata,
    AnalyticsEvaluationRunReport,
    AnalyticsIsolatedQueryDiagnostic,
)
from app.schemas.analytics_query import QueryDecision, QueryIntent
from app.schemas.analytics_query_execution import (
    AnalyticsQueryExecutionDecision,
)
from app.schemas.analytics_question_parsing import (
    AnalyticsQuestionParsingFailed,
)
from app.schemas.analytics_sql_validation import (
    SqlValidationAccepted,
    SqlValidationDecision,
)
from app.services.analytics_answer_service import build_analytics_answer
from app.services.analytics_evaluation_comparison_service import (
    assess_actual_case,
    build_isolated_query_diagnostic,
)
from app.services.analytics_query_context_service import get_terminal_message
from app.services.analytics_query_execution_service import (
    EXPECTED_READER_ROLE,
    SessionFactory,
    execute_validated_query,
)
from app.services.analytics_question_parsing_service import (
    BUSINESS_TIMEZONE,
    parse_analytics_question,
)
from app.services.analytics_sql_generation_service import (
    generate_sql_candidate,
)
from app.services.analytics_sql_validation_service import (
    validate_sql_candidate,
)


@dataclass(frozen=True)
class _QueryChainRun:
    """在运行器内部暂存 U6 至 U9 的真实调用现场。"""

    raw_sql: str | None = None
    sql_model_name: str | None = None
    sql_validation: SqlValidationDecision | None = None
    referenced_safe_objects: tuple[AnalyticsSafeDataSource, ...] = ()
    database_execution_called: bool = False
    query_execution: AnalyticsQueryExecutionDecision | None = None
    answer: AnalyticsAnswerDecision | None = None


def load_frozen_evaluation_dataset(
    dataset_path: Path,
) -> tuple[AnalyticsEvaluationDataset, str]:
    """按原始字节读取冻结评测集，并同时返回可复现 SHA-256。"""
    dataset_bytes = dataset_path.read_bytes()
    dataset = AnalyticsEvaluationDataset.model_validate_json(dataset_bytes)
    if dataset.status != AnalyticsEvaluationDatasetStatus.FROZEN:
        raise ValueError("U11 只允许运行已经冻结的评测集")
    return dataset, sha256(dataset_bytes).hexdigest()


def _extract_referenced_safe_objects(
    raw_sql: str,
) -> tuple[AnalyticsSafeDataSource, ...]:
    """按 SQL AST 出现顺序提取并去重三个受控安全对象。"""
    try:
        statement = sqlglot.parse_one(raw_sql, dialect="postgres")
    except sqlglot.ParseError:
        return ()

    referenced: list[AnalyticsSafeDataSource] = []
    for table in statement.find_all(sqlglot.exp.Table):
        if table.db != "analytics_safe":
            continue
        try:
            safe_object = AnalyticsSafeDataSource(
                f"{table.db}.{table.name}"
            )
        except ValueError:
            continue
        if safe_object not in referenced:
            referenced.append(safe_object)
    return tuple(referenced)


def _run_query_chain(
    *,
    intent: QueryIntent,
    request_at: datetime,
    sql_generation_client: OpenAI,
    sql_generation_model: str,
    session_factory: SessionFactory | None,
) -> _QueryChainRun:
    """按 U6、U7、U8、U9 顺序运行一次查询链并保留真实现场。"""
    try:
        candidate = generate_sql_candidate(
            intent=intent,
            client=sql_generation_client,
            model_name=sql_generation_model,
        )
    except Exception:
        return _QueryChainRun()

    raw_sql = candidate.raw_sql
    referenced_safe_objects = _extract_referenced_safe_objects(raw_sql)
    try:
        validation = validate_sql_candidate(raw_sql)
    except Exception:
        return _QueryChainRun(
            raw_sql=raw_sql,
            sql_model_name=candidate.model_name,
            referenced_safe_objects=referenced_safe_objects,
        )

    if not isinstance(validation, SqlValidationAccepted):
        return _QueryChainRun(
            raw_sql=raw_sql,
            sql_model_name=candidate.model_name,
            sql_validation=validation,
            referenced_safe_objects=referenced_safe_objects,
        )

    try:
        execution = execute_validated_query(
            validation.query,
            session_factory=session_factory,
        )
    except Exception:
        return _QueryChainRun(
            raw_sql=raw_sql,
            sql_model_name=candidate.model_name,
            sql_validation=validation,
            referenced_safe_objects=referenced_safe_objects,
            database_execution_called=True,
        )

    try:
        answer = build_analytics_answer(
            intent=intent,
            execution=execution,
            request_at=request_at,
        )
    except Exception:
        answer = None

    return _QueryChainRun(
        raw_sql=raw_sql,
        sql_model_name=candidate.model_name,
        sql_validation=validation,
        referenced_safe_objects=referenced_safe_objects,
        database_execution_called=True,
        query_execution=execution,
        answer=answer,
    )


def run_actual_question(
    *,
    case_id: str,
    question: str,
    request_at: datetime,
    question_parsing_client: OpenAI,
    question_parsing_model: str,
    sql_generation_client: OpenAI,
    sql_generation_model: str,
    session_factory: SessionFactory | None = None,
) -> AnalyticsEvaluationActualCaseRun:
    """只接收系统输入字段，运行一条不读取 expected_* 的真实轨迹。"""
    parsing = parse_analytics_question(
        question=question,
        request_at=request_at,
        client=question_parsing_client,
        model_name=question_parsing_model,
    )
    if isinstance(parsing, AnalyticsQuestionParsingFailed):
        return AnalyticsEvaluationActualCaseRun(
            case_id=case_id,
            question=question,
            request_at=request_at,
            question_parsing=parsing,
            sql_generation_called=False,
            database_execution_called=False,
        )

    resolved = parsing.resolved_decision
    if not isinstance(resolved, QueryDecision):
        return AnalyticsEvaluationActualCaseRun(
            case_id=case_id,
            question=question,
            request_at=request_at,
            question_parsing=parsing,
            terminal_message=get_terminal_message(resolved),
            sql_generation_called=False,
            database_execution_called=False,
        )

    query_chain = _run_query_chain(
        intent=resolved.intent,
        request_at=request_at,
        sql_generation_client=sql_generation_client,
        sql_generation_model=sql_generation_model,
        session_factory=session_factory,
    )
    return AnalyticsEvaluationActualCaseRun(
        case_id=case_id,
        question=question,
        request_at=request_at,
        question_parsing=parsing,
        sql_generation_called=True,
        raw_sql=query_chain.raw_sql,
        sql_model_name=query_chain.sql_model_name,
        sql_validation=query_chain.sql_validation,
        referenced_safe_objects=query_chain.referenced_safe_objects,
        database_execution_called=query_chain.database_execution_called,
        query_execution=query_chain.query_execution,
        answer=query_chain.answer,
    )


def run_isolated_query_case(
    case: QueryEvaluationCase,
    *,
    sql_generation_client: OpenAI,
    sql_generation_model: str,
    session_factory: SessionFactory | None = None,
) -> AnalyticsIsolatedQueryDiagnostic:
    """显式注入冻结人工意图，独立诊断 U6 至 U9 查询链。"""
    query_chain = _run_query_chain(
        intent=case.expected_intent,
        request_at=case.request_at,
        sql_generation_client=sql_generation_client,
        sql_generation_model=sql_generation_model,
        session_factory=session_factory,
    )
    return build_isolated_query_diagnostic(
        case,
        raw_sql=query_chain.raw_sql,
        sql_model_name=query_chain.sql_model_name,
        sql_validation=query_chain.sql_validation,
        referenced_safe_objects=query_chain.referenced_safe_objects,
        database_execution_called=query_chain.database_execution_called,
        query_execution=query_chain.query_execution,
        answer=query_chain.answer,
    )


def run_evaluation_draft(
    *,
    dataset: AnalyticsEvaluationDataset,
    dataset_sha256: str,
    code_version: str,
    question_parsing_client: OpenAI,
    question_parsing_model: str,
    sql_generation_client: OpenAI,
    sql_generation_model: str,
    session_factory: SessionFactory | None = None,
    run_id: str | None = None,
) -> AnalyticsEvaluationRunReport:
    """运行全部端到端案例和 query 分层诊断，生成待人工审阅草稿。"""
    if dataset.status != AnalyticsEvaluationDatasetStatus.FROZEN:
        raise ValueError("U11 只允许运行已经冻结的评测集")
    if dataset.frozen_at is None:
        raise ValueError("冻结评测集必须包含 frozen_at")

    started_at = datetime.now(ZoneInfo(BUSINESS_TIMEZONE))
    actual_case_runs = tuple(
        run_actual_question(
            case_id=case.case_id,
            question=case.question,
            request_at=case.request_at,
            question_parsing_client=question_parsing_client,
            question_parsing_model=question_parsing_model,
            sql_generation_client=sql_generation_client,
            sql_generation_model=sql_generation_model,
            session_factory=session_factory,
        )
        for case in dataset.cases
    )
    case_assessments = tuple(
        assess_actual_case(case, actual)
        for case, actual in zip(
            dataset.cases,
            actual_case_runs,
            strict=True,
        )
    )
    query_cases = tuple(
        case
        for case in dataset.cases
        if isinstance(case, QueryEvaluationCase)
    )
    isolated_diagnostics = tuple(
        run_isolated_query_case(
            case,
            sql_generation_client=sql_generation_client,
            sql_generation_model=sql_generation_model,
            session_factory=session_factory,
        )
        for case in query_cases
    )
    completed_at = datetime.now(ZoneInfo(BUSINESS_TIMEZONE))
    metadata = AnalyticsEvaluationRunMetadata(
        run_id=(
            run_id
            if run_id is not None
            else started_at.strftime("stage3-u11-%Y%m%dT%H%M%S%z")
        ),
        dataset_id=dataset.dataset_id,
        dataset_version=dataset.dataset_version,
        dataset_frozen_at=dataset.frozen_at,
        dataset_sha256=dataset_sha256,
        code_version=code_version,
        question_parsing_model=question_parsing_model,
        sql_generation_model=sql_generation_model,
        question_parsing_temperature=0.0,
        sql_generation_temperature=0.0,
        reader_role=EXPECTED_READER_ROLE,
        started_at=started_at,
        completed_at=completed_at,
    )
    return AnalyticsEvaluationRunReport(
        finalized=False,
        metadata=metadata,
        actual_case_runs=actual_case_runs,
        case_assessments=case_assessments,
        isolated_query_diagnostics=isolated_diagnostics,
    )


def reassess_evaluation_draft(
    dataset: AnalyticsEvaluationDataset,
    report: AnalyticsEvaluationRunReport,
) -> AnalyticsEvaluationRunReport:
    """保留真实调用现场，只用当前比较规则重新生成草稿判定。"""
    if report.finalized:
        raise ValueError("最终报告不能退回草稿重新判定")
    if report.metadata.dataset_id != dataset.dataset_id or (
        report.metadata.dataset_version != dataset.dataset_version
    ):
        raise ValueError("报告与评测集身份不一致")

    cases_by_id = {case.case_id: case for case in dataset.cases}
    actual_case_runs = report.actual_case_runs
    reassessed_cases = tuple(
        assess_actual_case(cases_by_id[actual.case_id], actual)
        for actual in actual_case_runs
    )

    query_cases_by_id = {
        case.case_id: case
        for case in dataset.cases
        if isinstance(case, QueryEvaluationCase)
    }
    reassessed_diagnostics = tuple(
        build_isolated_query_diagnostic(
            query_cases_by_id[diagnostic.case_id],
            raw_sql=diagnostic.raw_sql,
            sql_model_name=diagnostic.sql_model_name,
            sql_validation=diagnostic.sql_validation,
            referenced_safe_objects=diagnostic.referenced_safe_objects,
            database_execution_called=isinstance(
                diagnostic.sql_validation,
                SqlValidationAccepted,
            ),
            query_execution=diagnostic.query_execution,
            answer=diagnostic.answer,
        )
        for diagnostic in report.isolated_query_diagnostics
    )
    return AnalyticsEvaluationRunReport(
        finalized=False,
        metadata=report.metadata,
        actual_case_runs=actual_case_runs,
        case_assessments=reassessed_cases,
        isolated_query_diagnostics=reassessed_diagnostics,
    )
