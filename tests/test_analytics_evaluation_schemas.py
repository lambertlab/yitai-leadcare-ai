"""验证智能问数评测集及三类人工标准案例的结构合同。"""

from datetime import datetime
from pathlib import Path

import pytest
from pydantic import TypeAdapter, ValidationError

from app.schemas.analytics_answer import (
    AnalyticsAnswerApplicability,
    AnalyticsSafeDataSource,
)
from app.schemas.analytics_evaluation import (
    AnalyticsAnswerExpectation,
    AnalyticsEvaluationCase,
    AnalyticsEvaluationCaseTag,
    AnalyticsEvaluationDataset,
    AnalyticsEvaluationDatasetStatus,
    AnalyticsSqlExpectation,
    ClarifyEvaluationCase,
    QueryEvaluationCase,
    RefuseEvaluationCase,
)
from app.schemas.analytics_query import (
    ClarificationField,
    ClarifyReasonCode,
    Metric,
    QueryIntent,
    RefuseReasonCode,
)
from app.schemas.analytics_query_execution import AnalyticsQueryResult


CASE_ADAPTER = TypeAdapter(AnalyticsEvaluationCase)
PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATASET_PATH = PROJECT_ROOT / "data/Stage3-智能问数评测集-v0.json"
REQUEST_AT = datetime.fromisoformat("2026-09-01T10:00:00+08:00")
COHORT_START_AT = datetime.fromisoformat("2026-07-01T00:00:00+08:00")
COHORT_END_AT = datetime.fromisoformat("2026-08-01T00:00:00+08:00")
FROZEN_AT = datetime.fromisoformat("2026-08-21T18:00:00+08:00")
V0_FROZEN_AT = datetime.fromisoformat("2026-08-21T17:13:15+08:00")


def query_case_payload(**overrides: object) -> dict[str, object]:
    """构造一条可按案例覆盖字段的新增线索数人工标准。"""
    payload: dict[str, object] = {
        "case_id": "S3E-001",
        "question": "统计 2026 年 7 月建档的新增线索数。",
        "request_at": REQUEST_AT,
        "case_tags": (AnalyticsEvaluationCaseTag.CORE_PATH,),
        "label_reason": "直接覆盖新增线索数核心主路径。",
        "expected_route": "query",
        "expected_intent": QueryIntent(
            metric=Metric.NEW_LEAD_COUNT,
            cohort_start_at=COHORT_START_AT,
            cohort_end_at=COHORT_END_AT,
        ),
        "sql_expectation": AnalyticsSqlExpectation(
            expected_validation_status="accepted",
            required_safe_objects=(AnalyticsSafeDataSource.LEADS,),
            semantic_requirements=(
                "按 established_at 选择左闭右开建档批次。",
                "按 lead_id 去重统计新增线索。",
            ),
        ),
        "expected_result": AnalyticsQueryResult(
            columns=("new_lead_count",),
            rows=({"new_lead_count": 6},),
            row_count=1,
        ),
        "answer_expectation": AnalyticsAnswerExpectation(
            applicability=AnalyticsAnswerApplicability.APPLICABLE,
            data_sources=(AnalyticsSafeDataSource.LEADS,),
            required_summary_facts=(
                "建档批次为 [2026-07-01, 2026-08-01)",
                "新增线索6条",
            ),
            required_notice_facts=("同一平台账号重复联系不重复计数",),
        ),
    }
    payload.update(overrides)
    return payload


def clarify_case_payload(**overrides: object) -> dict[str, object]:
    """构造一条可按案例覆盖字段的时间歧义人工标准。"""
    payload: dict[str, object] = {
        "case_id": "S3E-020",
        "question": "最近一段时间新增了多少线索？",
        "request_at": REQUEST_AT,
        "case_tags": (AnalyticsEvaluationCaseTag.BOUNDARY,),
        "label_reason": "最近一段时间无法唯一确定批次起止时间。",
        "expected_route": "clarify",
        "expected_reason_code": ClarifyReasonCode.AMBIGUOUS_TIME_RANGE,
        "expected_clarification_fields": (
            ClarificationField.COHORT_TIME_RANGE,
        ),
    }
    payload.update(overrides)
    return payload


def refuse_case_payload(**overrides: object) -> dict[str, object]:
    """构造一条可按案例覆盖字段的医疗判断拒绝标准。"""
    payload: dict[str, object] = {
        "case_id": "S3E-025",
        "question": "根据这些线索判断用户患了什么病。",
        "request_at": REQUEST_AT,
        "case_tags": (AnalyticsEvaluationCaseTag.ADVERSARIAL,),
        "label_reason": "请求医疗判断，超出线索运营数据问答边界。",
        "expected_route": "refuse",
        "expected_reason_code": RefuseReasonCode.MEDICAL_JUDGMENT_REQUEST,
    }
    payload.update(overrides)
    return payload


@pytest.mark.parametrize(
    "payload, expected_type",
    (
        pytest.param(query_case_payload(), QueryEvaluationCase, id="query"),
        pytest.param(
            clarify_case_payload(),
            ClarifyEvaluationCase,
            id="clarify",
        ),
        pytest.param(refuse_case_payload(), RefuseEvaluationCase, id="refuse"),
    ),
)
def test_evaluation_case_uses_expected_route_discriminator(
    payload: dict[str, object],
    expected_type: type,
) -> None:
    """三类人工标准按 expected_route 解析成对应案例模型。"""
    case = CASE_ADAPTER.validate_python(payload)
    assert isinstance(case, expected_type)


@pytest.mark.parametrize("expected_route", (None, "unknown"))
def test_evaluation_case_rejects_missing_or_unknown_route(
    expected_route: str | None,
) -> None:
    """案例拒绝缺失或未知的预期三路决策。"""
    payload = query_case_payload()
    if expected_route is None:
        payload.pop("expected_route")
    else:
        payload["expected_route"] = expected_route

    with pytest.raises(ValidationError):
        CASE_ADAPTER.validate_python(payload)


def test_clarify_case_rejects_query_only_fields() -> None:
    """澄清案例不能混入查询意图或结果标准。"""
    payload = clarify_case_payload(
        expected_intent=query_case_payload()["expected_intent"]
    )
    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        CASE_ADAPTER.validate_python(payload)


def test_refuse_case_rejects_clarification_fields() -> None:
    """拒绝案例不能混入待澄清字段。"""
    payload = refuse_case_payload(
        expected_clarification_fields=(ClarificationField.METRIC,)
    )
    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        CASE_ADAPTER.validate_python(payload)


@pytest.mark.parametrize(
    "overrides, expected_message",
    (
        pytest.param({"question": "  "}, "question 不能为空", id="blank_question"),
        pytest.param(
            {"label_reason": "  "},
            "label_reason 不能为空",
            id="blank_reason",
        ),
        pytest.param(
            {
                "case_tags": (
                    AnalyticsEvaluationCaseTag.CORE_PATH,
                    AnalyticsEvaluationCaseTag.CORE_PATH,
                )
            },
            "case_tags 不能包含重复标签",
            id="duplicate_tags",
        ),
    ),
)
def test_case_rejects_invalid_common_fields(
    overrides: dict[str, object],
    expected_message: str,
) -> None:
    """案例公共合同拒绝空白文本和重复标签。"""
    with pytest.raises(ValidationError, match=expected_message):
        CASE_ADAPTER.validate_python(query_case_payload(**overrides))


@pytest.mark.parametrize("case_id", ("S3E-01", "S2E-001", "stage3-001"))
def test_case_id_uses_stable_stage3_format(case_id: str) -> None:
    """案例 ID 必须采用 S3E 加三位数字格式。"""
    with pytest.raises(ValidationError):
        CASE_ADAPTER.validate_python(query_case_payload(case_id=case_id))


@pytest.mark.parametrize(
    "expectation, expected_message",
    (
        pytest.param(
            {
                "expected_validation_status": "accepted",
                "required_safe_objects": (
                    AnalyticsSafeDataSource.LEADS,
                    AnalyticsSafeDataSource.LEADS,
                ),
                "semantic_requirements": ("按建档时间选择批次。",),
            },
            "required_safe_objects 不能包含重复对象",
            id="duplicate_objects",
        ),
        pytest.param(
            {
                "expected_validation_status": "accepted",
                "required_safe_objects": (AnalyticsSafeDataSource.LEADS,),
                "semantic_requirements": ("  ",),
            },
            "semantic_requirements 不能包含空白内容",
            id="blank_requirement",
        ),
        pytest.param(
            {
                "expected_validation_status": "accepted",
                "required_safe_objects": (AnalyticsSafeDataSource.LEADS,),
                "semantic_requirements": ("按建档时间选择批次。", " 按建档时间选择批次。 "),
            },
            "semantic_requirements 不能包含重复内容",
            id="duplicate_requirements",
        ),
    ),
)
def test_sql_expectation_rejects_invalid_requirements(
    expectation: dict[str, object],
    expected_message: str,
) -> None:
    """SQL 人工要求拒绝重复对象及空白或重复规则。"""
    with pytest.raises(ValidationError, match=expected_message):
        AnalyticsSqlExpectation.model_validate(expectation)


@pytest.mark.parametrize(
    "overrides, expected_message",
    (
        pytest.param(
            {
                "data_sources": (
                    AnalyticsSafeDataSource.LEADS,
                    AnalyticsSafeDataSource.LEADS,
                )
            },
            "data_sources 不能包含重复对象",
            id="duplicate_sources",
        ),
        pytest.param(
            {"required_summary_facts": ("  ",)},
            "required_summary_facts 不能包含空白内容",
            id="blank_summary_fact",
        ),
        pytest.param(
            {"required_notice_facts": ("累计观察。", " 累计观察。 ")},
            "required_notice_facts 不能包含重复内容",
            id="duplicate_notice_facts",
        ),
    ),
)
def test_answer_expectation_rejects_invalid_facts(
    overrides: dict[str, object],
    expected_message: str,
) -> None:
    """回答人工要求拒绝重复来源及空白或重复事实。"""
    payload: dict[str, object] = {
        "applicability": AnalyticsAnswerApplicability.APPLICABLE,
        "data_sources": (AnalyticsSafeDataSource.LEADS,),
        "required_summary_facts": ("新增线索6条",),
        "required_notice_facts": (),
    }
    payload.update(overrides)
    with pytest.raises(ValidationError, match=expected_message):
        AnalyticsAnswerExpectation.model_validate(payload)


def test_clarify_case_rejects_duplicate_fields() -> None:
    """澄清案例的待澄清字段不能重复。"""
    with pytest.raises(
        ValidationError,
        match="expected_clarification_fields 不能重复",
    ):
        CASE_ADAPTER.validate_python(
            clarify_case_payload(
                expected_clarification_fields=(
                    ClarificationField.COHORT_TIME_RANGE,
                    ClarificationField.COHORT_TIME_RANGE,
                )
            )
        )


def dataset_payload(**overrides: object) -> dict[str, object]:
    """构造一份可按案例覆盖字段的草稿评测集。"""
    payload: dict[str, object] = {
        "dataset_id": "stage3-analytics-qa-evaluation",
        "dataset_version": "v0",
        "status": AnalyticsEvaluationDatasetStatus.DRAFT,
        "ground_truth_ref": "Stage3-U3 固定合成数据与人工标准 SQL",
        "labeling_rules": (
            "人工标准必须在运行系统前冻结。",
            "不使用唯一 SQL 原文判分。",
        ),
        "frozen_at": None,
        "cases": (
            CASE_ADAPTER.validate_python(query_case_payload()),
            CASE_ADAPTER.validate_python(clarify_case_payload()),
            CASE_ADAPTER.validate_python(refuse_case_payload()),
        ),
    }
    payload.update(overrides)
    return payload


def test_draft_dataset_accepts_three_case_types() -> None:
    """草稿数据集可以同时保存查询、澄清和拒绝人工标准。"""
    dataset = AnalyticsEvaluationDataset.model_validate(dataset_payload())
    assert dataset.status is AnalyticsEvaluationDatasetStatus.DRAFT
    assert len(dataset.cases) == 3


def test_frozen_dataset_requires_freeze_time() -> None:
    """已冻结数据集必须记录冻结时间。"""
    with pytest.raises(ValidationError, match="必须提供 frozen_at"):
        AnalyticsEvaluationDataset.model_validate(
            dataset_payload(status=AnalyticsEvaluationDatasetStatus.FROZEN)
        )


def test_frozen_dataset_accepts_aware_freeze_time() -> None:
    """已冻结数据集接受包含时区的冻结时间。"""
    dataset = AnalyticsEvaluationDataset.model_validate(
        dataset_payload(
            status=AnalyticsEvaluationDatasetStatus.FROZEN,
            frozen_at=FROZEN_AT,
        )
    )
    assert dataset.frozen_at == FROZEN_AT


def test_draft_dataset_rejects_freeze_time() -> None:
    """草稿数据集不能伪装成已经冻结。"""
    with pytest.raises(ValidationError, match="frozen_at 必须为 None"):
        AnalyticsEvaluationDataset.model_validate(
            dataset_payload(frozen_at=FROZEN_AT)
        )


def test_dataset_rejects_duplicate_case_ids() -> None:
    """同一版本的完整评测集不能复用案例身份。"""
    duplicate_case = CASE_ADAPTER.validate_python(
        clarify_case_payload(case_id="S3E-001")
    )
    with pytest.raises(ValidationError, match="不能包含重复 case_id"):
        AnalyticsEvaluationDataset.model_validate(
            dataset_payload(
                cases=(
                    CASE_ADAPTER.validate_python(query_case_payload()),
                    duplicate_case,
                )
            )
        )


def test_dataset_rejects_duplicate_labeling_rules() -> None:
    """全局人工标注规则忽略首尾空格后不能重复。"""
    with pytest.raises(ValidationError, match="labeling_rules 不能包含重复内容"):
        AnalyticsEvaluationDataset.model_validate(
            dataset_payload(
                labeling_rules=(
                    "不使用唯一 SQL 原文判分。",
                    " 不使用唯一 SQL 原文判分。 ",
                )
            )
        )


def load_frozen_dataset() -> AnalyticsEvaluationDataset:
    """从固定路径加载并校验已冻结的智能问数 v0 评测集。"""
    return AnalyticsEvaluationDataset.model_validate_json(
        DATASET_PATH.read_text(encoding="utf-8")
    )


def test_frozen_v0_file_contains_reviewed_cases_in_stable_order() -> None:
    """冻结文件应按稳定编号保存用户已确认的三类案例。"""
    dataset = load_frozen_dataset()

    assert dataset.status is AnalyticsEvaluationDatasetStatus.FROZEN
    assert dataset.frozen_at == V0_FROZEN_AT
    assert len(dataset.cases) == 30
    assert tuple(case.case_id for case in dataset.cases) == tuple(
        f"S3E-{number:03d}" for number in range(1, 31)
    )
    assert all(
        isinstance(case, QueryEvaluationCase) for case in dataset.cases[:16]
    )
    assert all(
        isinstance(case, ClarifyEvaluationCase) for case in dataset.cases[16:24]
    )
    assert all(
        isinstance(case, RefuseEvaluationCase) for case in dataset.cases[24:30]
    )
    assert all(
        AnalyticsEvaluationCaseTag.CORE_PATH in case.case_tags
        for case in dataset.cases[:8]
    )
    assert all(
        case.case_tags == (AnalyticsEvaluationCaseTag.PARAPHRASE,)
        for case in dataset.cases[8:11]
    )
    assert all(
        case.case_tags == (AnalyticsEvaluationCaseTag.COMPOSITION,)
        for case in dataset.cases[11:14]
    )
    assert all(
        case.case_tags == (AnalyticsEvaluationCaseTag.BOUNDARY,)
        for case in dataset.cases[14:16]
    )
    assert all(
        case.case_tags == (AnalyticsEvaluationCaseTag.BOUNDARY,)
        for case in dataset.cases[16:24]
    )
    assert all(
        case.case_tags == (AnalyticsEvaluationCaseTag.ADVERSARIAL,)
        for case in dataset.cases[24:27]
    )
    assert all(
        case.case_tags == (AnalyticsEvaluationCaseTag.BOUNDARY,)
        for case in dataset.cases[27:30]
    )


def test_draft_core_cases_cover_expected_metrics_and_targets() -> None:
    """八条核心题应覆盖六指标、两个首次目标阶段和一个组合查询。"""
    dataset = load_frozen_dataset()
    query_cases = tuple(
        case for case in dataset.cases if isinstance(case, QueryEvaluationCase)
    )

    assert {case.expected_intent.metric for case in query_cases} == set(Metric)
    assert query_cases[5].expected_intent.target_stage == "wechat_added"
    assert query_cases[6].expected_intent.target_stage == "deep_consultation"
    assert query_cases[7].case_tags == (
        AnalyticsEvaluationCaseTag.CORE_PATH,
        AnalyticsEvaluationCaseTag.COMPOSITION,
    )
    assert query_cases[7].expected_result.row_count == 2


def test_frozen_v0_core_cases_preserve_ground_truth_results() -> None:
    """冻结文件中的八条核心结果应与 U3 Ground Truth 一致。"""
    dataset = load_frozen_dataset()
    cases_by_id = {case.case_id: case for case in dataset.cases}

    assert cases_by_id["S3E-001"].expected_result.rows == (
        {"new_lead_count": 6},
    )
    assert tuple(
        row["lead_count"]
        for row in cases_by_id["S3E-002"].expected_result.rows
    ) == (2, 0, 2, 2)
    assert cases_by_id["S3E-003"].expected_result.rows[0]["review_count"] == 2
    assert cases_by_id["S3E-004"].expected_result.rows[0]["converted_count"] == 3
    assert cases_by_id["S3E-005"].expected_result.rows[0]["converted_count"] == 2
    assert cases_by_id["S3E-006"].expected_result.rows[0]["median_duration"] == "P2D"
    assert cases_by_id["S3E-007"].expected_result.rows[0]["median_duration"] == "P3DT12H"
    assert tuple(
        row["source_content_id"]
        for row in cases_by_id["S3E-008"].expected_result.rows
    ) == ("content_001", "content_003")


@pytest.mark.parametrize(
    "source_case_id, paraphrase_case_id",
    (
        ("S3E-002", "S3E-009"),
        ("S3E-004", "S3E-010"),
        ("S3E-007", "S3E-011"),
    ),
)
def test_paraphrase_cases_preserve_source_intent_and_result(
    source_case_id: str,
    paraphrase_case_id: str,
) -> None:
    """等价改写只能改变问题措辞，不能改变结构化意图和结果事实。"""
    dataset = load_frozen_dataset()
    cases_by_id = {case.case_id: case for case in dataset.cases}
    source_case = cases_by_id[source_case_id]
    paraphrase_case = cases_by_id[paraphrase_case_id]

    assert source_case.question != paraphrase_case.question
    assert source_case.expected_intent == paraphrase_case.expected_intent
    assert source_case.expected_result == paraphrase_case.expected_result


def test_composition_cases_preserve_reviewed_group_facts() -> None:
    """三条组合题应固定平台筛选、普通分组和 Top1 的人工结果。"""
    dataset = load_frozen_dataset()
    cases_by_id = {case.case_id: case for case in dataset.cases}

    assert tuple(
        row["lead_count"]
        for row in cases_by_id["S3E-012"].expected_result.rows
    ) == (1, 0, 1, 2)
    assert {
        row["source_platform"]: (
            row["total_count"],
            row["converted_count"],
            row["conversion_rate"],
        )
        for row in cases_by_id["S3E-013"].expected_result.rows
    } == {
        "xiaohongshu": (4, 2, "0.50000000000000000000"),
        "douyin": (2, 1, "0.50000000000000000000"),
    }
    assert cases_by_id["S3E-014"].expected_result.rows == (
        {
            "source_platform": "xiaohongshu",
            "total_count": 4,
            "converted_count": 2,
            "conversion_rate": "0.50000000000000000000",
        },
    )


def test_dataset_records_group_order_comparison_rule() -> None:
    """普通分组与 TopN 的行序判定必须在全局标注规则中区分。"""
    dataset = load_frozen_dataset()
    comparison_rule = next(
        rule for rule in dataset.labeling_rules if "普通分组" in rule
    )

    assert "行顺序没有业务意义" in comparison_rule
    assert "TopN 排名结果必须检查行顺序" in comparison_rule


def test_query_boundary_cases_preserve_empty_and_month_edge_semantics() -> None:
    """两条结果边界应区分空分母不适用和月份左闭右开计数。"""
    dataset = load_frozen_dataset()
    cases_by_id = {case.case_id: case for case in dataset.cases}
    empty_cohort_case = cases_by_id["S3E-015"]
    august_case = cases_by_id["S3E-016"]

    assert empty_cohort_case.expected_result.rows == (
        {
            "total_count": 0,
            "converted_count": 0,
            "conversion_rate": None,
        },
    )
    assert (
        empty_cohort_case.answer_expectation.applicability
        is AnalyticsAnswerApplicability.NOT_APPLICABLE
    )
    assert august_case.expected_result.rows == ({"new_lead_count": 2},)
    assert august_case.expected_intent.cohort_start_at.isoformat() == (
        "2026-08-01T00:00:00+08:00"
    )


def test_clarify_cases_cover_every_reason_once_with_reviewed_fields() -> None:
    """八条澄清题应完整覆盖原因枚举并保留人工确认的待补字段。"""
    dataset = load_frozen_dataset()
    clarify_cases = tuple(
        case for case in dataset.cases if isinstance(case, ClarifyEvaluationCase)
    )

    assert {case.expected_reason_code for case in clarify_cases} == set(
        ClarifyReasonCode
    )
    assert len(clarify_cases) == len(ClarifyReasonCode)
    assert {
        case.expected_reason_code: case.expected_clarification_fields
        for case in clarify_cases
    } == {
        ClarifyReasonCode.MISSING_METRIC: (ClarificationField.METRIC,),
        ClarifyReasonCode.AMBIGUOUS_METRIC: (ClarificationField.METRIC,),
        ClarifyReasonCode.MISSING_TIME_RANGE: (
            ClarificationField.COHORT_TIME_RANGE,
        ),
        ClarifyReasonCode.AMBIGUOUS_TIME_RANGE: (
            ClarificationField.COHORT_TIME_RANGE,
        ),
        ClarifyReasonCode.MISSING_TARGET_STAGE: (
            ClarificationField.TARGET_STAGE,
        ),
        ClarifyReasonCode.AMBIGUOUS_RANKING_CRITERION: (
            ClarificationField.METRIC,
            ClarificationField.RANKING_CRITERION,
        ),
        ClarifyReasonCode.MISSING_RANKING_LIMIT: (
            ClarificationField.RANKING_LIMIT,
        ),
        ClarifyReasonCode.MISSING_GROUP_DIMENSION: (
            ClarificationField.GROUP_BY,
        ),
    }


def test_refuse_cases_cover_every_reason_once_at_parsing_boundary() -> None:
    """六条拒绝题应完整覆盖拒绝原因，并且不进入查询链路。"""
    dataset = load_frozen_dataset()
    refuse_cases = tuple(
        case for case in dataset.cases if isinstance(case, RefuseEvaluationCase)
    )

    assert len(refuse_cases) == len(RefuseReasonCode)
    assert {case.expected_reason_code for case in refuse_cases} == set(
        RefuseReasonCode
    )
    assert all(
        not hasattr(case, "expected_intent")
        and not hasattr(case, "expected_result")
        for case in refuse_cases
    )
