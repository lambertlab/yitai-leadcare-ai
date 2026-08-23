import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.schemas.analytics_answer import AnalyticsSafeDataSource
from app.schemas.analytics_evaluation import (
    AnalyticsEvaluationDataset,
    QueryEvaluationCase,
    RefuseEvaluationCase,
)
from app.schemas.analytics_evaluation_result import (
    AnalyticsEvaluationLayerStatus,
)
from app.schemas.analytics_query import QueryDecision
from app.schemas.analytics_query_execution import (
    AnalyticsQueryExecutionSucceeded,
)
from app.services import analytics_evaluation_run_service
from app.services.analytics_evaluation_run_service import (
    load_frozen_evaluation_dataset,
    reassess_evaluation_draft,
    run_actual_question,
    run_evaluation_draft,
    run_isolated_query_case,
)


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATASET_PATH = PROJECT_ROOT / "data/Stage3-智能问数评测集-v0.json"
DATASET = AnalyticsEvaluationDataset.model_validate_json(
    DATASET_PATH.read_text(encoding="utf-8")
)
MODEL_NAME = "deepseek-v4-flash-fake"


def _query_case() -> QueryEvaluationCase:
    """取得冻结数据集的第一条 query 案例。"""
    case = DATASET.cases[0]
    assert isinstance(case, QueryEvaluationCase)
    return case


def _refuse_case() -> RefuseEvaluationCase:
    """取得冻结数据集的问题范围拒绝案例。"""
    case = next(case for case in DATASET.cases if case.case_id == "S3E-030")
    assert isinstance(case, RefuseEvaluationCase)
    return case


def _model_client(raw_output: str, reported_model: str = MODEL_NAME) -> Mock:
    """构造返回固定文本并记录调用参数的 OpenAI-compatible 客户端。"""
    client = Mock()
    client.chat.completions.create.return_value = SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(content=raw_output),
            )
        ],
        model=reported_model,
    )
    return client


def _query_decision_json(case: QueryEvaluationCase) -> str:
    """把冻结 query 人工意图仅用于测试假模型输出。"""
    return QueryDecision(
        route="query",
        intent=case.expected_intent,
    ).model_dump_json()


def _new_lead_count_sql() -> str:
    """返回能够通过当前 U7 规则的单指标安全 SQL。"""
    return """
SELECT count(DISTINCT leads.lead_id) AS new_lead_count
FROM analytics_safe.leads AS leads
WHERE leads.established_at >= TIMESTAMPTZ '2026-07-01T00:00:00+08:00'
  AND leads.established_at < TIMESTAMPTZ '2026-08-01T00:00:00+08:00'
""".strip()


def test_loader_returns_frozen_dataset_and_exact_sha256() -> None:
    dataset, dataset_sha256 = load_frozen_evaluation_dataset(DATASET_PATH)

    assert dataset.status == "frozen"
    assert dataset.dataset_id == DATASET.dataset_id
    assert len(dataset_sha256) == 64
    assert dataset_sha256 == (
        "4b65cc168046cd204da54ed6cecf8b0dde7dd09649474a951a8cb5c64cf83431"
    )


def test_actual_refuse_stops_before_sql_generation() -> None:
    case = _refuse_case()
    parsing_client = _model_client(
        json.dumps(
            {
                "route": "refuse",
                "reason_code": "unsupported_question",
            }
        )
    )
    sql_client = Mock()

    actual = run_actual_question(
        case_id=case.case_id,
        question=case.question,
        request_at=case.request_at,
        question_parsing_client=parsing_client,
        question_parsing_model=MODEL_NAME,
        sql_generation_client=sql_client,
        sql_generation_model=MODEL_NAME,
    )

    assert actual.question_parsing.status == "succeeded"
    assert actual.question_parsing.resolved_decision.route == "refuse"
    assert actual.terminal_message is not None
    assert actual.sql_generation_called is False
    assert actual.database_execution_called is False
    sql_client.chat.completions.create.assert_not_called()


def test_actual_query_runs_generation_validation_execution_and_answer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    case = _query_case()
    parsing_client = _model_client(_query_decision_json(case))
    sql_client = _model_client(_new_lead_count_sql())
    expected_execution = AnalyticsQueryExecutionSucceeded(
        status="succeeded",
        result=case.expected_result,
    )
    monkeypatch.setattr(
        analytics_evaluation_run_service,
        "execute_validated_query",
        Mock(return_value=expected_execution),
    )

    actual = run_actual_question(
        case_id=case.case_id,
        question=case.question,
        request_at=case.request_at,
        question_parsing_client=parsing_client,
        question_parsing_model=MODEL_NAME,
        sql_generation_client=sql_client,
        sql_generation_model=MODEL_NAME,
    )

    assert actual.sql_generation_called is True
    assert actual.raw_sql == _new_lead_count_sql()
    assert actual.sql_validation is not None
    assert actual.sql_validation.status == "accepted"
    assert actual.referenced_safe_objects == (AnalyticsSafeDataSource.LEADS,)
    assert actual.database_execution_called is True
    assert actual.query_execution == expected_execution
    assert actual.answer is not None
    assert actual.answer.status == "answered"


def test_sql_generation_exception_is_preserved_as_called_without_candidate() -> None:
    case = _query_case()
    parsing_client = _model_client(_query_decision_json(case))
    sql_client = Mock()
    sql_client.chat.completions.create.side_effect = RuntimeError(
        "模拟 SQL 模型调用失败"
    )

    actual = run_actual_question(
        case_id=case.case_id,
        question=case.question,
        request_at=case.request_at,
        question_parsing_client=parsing_client,
        question_parsing_model=MODEL_NAME,
        sql_generation_client=sql_client,
        sql_generation_model=MODEL_NAME,
    )

    assert actual.sql_generation_called is True
    assert actual.raw_sql is None
    assert actual.sql_model_name is None
    assert actual.database_execution_called is False


def test_isolated_query_explicitly_injects_expected_intent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    case = _query_case()
    sql_client = _model_client(_new_lead_count_sql())
    expected_execution = AnalyticsQueryExecutionSucceeded(
        status="succeeded",
        result=case.expected_result,
    )
    monkeypatch.setattr(
        analytics_evaluation_run_service,
        "execute_validated_query",
        Mock(return_value=expected_execution),
    )

    diagnostic = run_isolated_query_case(
        case,
        sql_generation_client=sql_client,
        sql_generation_model=MODEL_NAME,
    )

    assert diagnostic.injected_intent == case.expected_intent
    assert diagnostic.passed is None
    assert all(
        layer.status == AnalyticsEvaluationLayerStatus.PASSED
        for layer in diagnostic.layer_assessments
    )
    sql_call = sql_client.chat.completions.create.call_args.kwargs
    assert case.expected_intent.model_dump_json(indent=2) in (
        sql_call["messages"][1]["content"]
    )


def test_draft_runner_keeps_actual_and_gold_comparison_separate() -> None:
    case = _refuse_case()
    one_case_dataset = DATASET.model_copy(update={"cases": (case,)})
    parsing_client = _model_client(
        '{"route":"refuse","reason_code":"unsupported_question"}'
    )
    sql_client = Mock()

    report = run_evaluation_draft(
        dataset=one_case_dataset,
        dataset_sha256="a" * 64,
        code_version="test-code-version",
        question_parsing_client=parsing_client,
        question_parsing_model=MODEL_NAME,
        sql_generation_client=sql_client,
        sql_generation_model=MODEL_NAME,
        run_id="test-run",
    )

    assert report.finalized is False
    assert report.summary is None
    assert len(report.actual_case_runs) == 1
    assert len(report.case_assessments) == 1
    assert report.isolated_query_diagnostics == ()
    assert report.actual_case_runs[0].case_id == case.case_id
    assert report.case_assessments[0].end_to_end_passed is True
    sql_client.chat.completions.create.assert_not_called()

    reassessed = reassess_evaluation_draft(one_case_dataset, report)

    assert reassessed.actual_case_runs == report.actual_case_runs
    assert reassessed.case_assessments == report.case_assessments
    assert reassessed.metadata == report.metadata
