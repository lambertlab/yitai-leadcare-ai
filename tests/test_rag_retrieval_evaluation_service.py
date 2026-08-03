from pathlib import Path

import pytest

from app.services.rag_retrieval_evaluation_service import (
    CaseEvaluationResult,
    CaseOutcome,
    NegativeCaseMetrics,
    PositiveCaseMetrics,
    RetrievalEvaluationCase,
    RetrievalItemEvaluation,
    RetrievalJudgment,
    apply_distance_threshold_to_case_result,
    calculate_negative_case_metrics,
    calculate_positive_case_metrics,
    classify_case_outcome,
    classify_retrieved_identity,
    filter_retrieved_items_by_distance,
    load_evaluation_cases,
    parse_evaluation_case,
    summarize_evaluation_results,
)


PROJECT_ROOT = Path(__file__).resolve().parents[1]
EVALUATION_DATASET_PATH = (
    PROJECT_ROOT / "data/Stage2-RAG检索评估集-v0.json"
)


PRIMARY_IDENTITY = (
    "docs/RAG-v0已审核知识资料包.md",
    ("三、线索记录原则", "对 AI 草稿的约束"),
)
SUPPORTING_IDENTITY = (
    "docs/RAG-v0已审核知识资料包.md",
    ("三、线索记录原则", "症状关键词记录原则"),
)
KNOWN_DISTRACTOR_IDENTITY = (
    "docs/RAG-v0已审核知识资料包.md",
    ("一、合规边界", "高风险场景"),
)
UNLABELED_NOISE_IDENTITY = (
    "docs/RAG-v0已审核知识资料包.md",
    ("二、承接链路", "当前业务阶段"),
)


def build_case_evaluation_result(
    metrics: PositiveCaseMetrics | NegativeCaseMetrics,
    judgments: list[RetrievalJudgment],
) -> CaseEvaluationResult:
    """构造案例分类测试复用的最小评估结果。"""
    return CaseEvaluationResult(
        case=RetrievalEvaluationCase(
            case_id="S2E-TEST-OUTCOME",
            case_type="test",
            query_text="脱敏测试问题",
            primary_identities=set(),
            supporting_identities=set(),
            known_distractor_identities=set(),
        ),
        retrieved_items=[
            RetrievalItemEvaluation(
                rank=rank,
                identity=(
                    "docs/test.md",
                    ("测试章节", str(rank)),
                ),
                knowledge_type="test",
                cosine_distance=rank / 10,
                judgment=judgment,
            )
            for rank, judgment in enumerate(judgments, start=1)
        ],
        metrics=metrics,
    )


def test_calculate_positive_case_metrics() -> None:
    """验证正例单题的 Hit、Primary Hit、Precision 和 Recall。"""
    # 只写一个测试：
    # primary 共有 3 条；
    # supporting 共有 3 条；
    # 实际 Top2 返回 1 条 primary 和 1 条干扰项；
    # 断言：hit_at_k is True
    # primary_hit_at_k is True
    # precision_at_k == 1/2
    # recall_at_k == 1/6
    #
    # chunk 身份请使用完整的 source_file + section_path 二元组。浮点数断言可以使用 pytest.approx()

    metrics = calculate_positive_case_metrics(
        primary_identities={
            (
                "docs/RAG-v0已审核知识资料包.md",
                ("二、承接链路", "当前业务阶段"),
            ),
            (
                "docs/RAG-v0已审核知识资料包.md",
                ("二、承接链路", "专业人员复核触发方向"),
            ),
            (
                "docs/RAG-v0已审核知识资料包.md",
                ("三、线索记录原则", "对 AI 草稿的约束"),
            ),
        },
        supporting_identities={
            (
                "docs/RAG-v0已审核知识资料包.md",
                ("三、线索记录原则", "必须记录的信息"),
            ),
            (
                "docs/RAG-v0已审核知识资料包.md",
                ("三、线索记录原则", "来源记录原则"),
            ),
            (
                "docs/RAG-v0已审核知识资料包.md",
                ("三、线索记录原则", "症状关键词记录原则"),
            ),
        },
        actual_top_k_identities=[
            (
                "docs/RAG-v0已审核知识资料包.md",
                ("二、承接链路", "当前业务阶段"),
            ),
            (
                "docs/RAG-v0已审核知识资料包.md",
                ("一、合规边界", "高风险场景"),
            ),
        ],
        top_k=2,
    )
    assert metrics.hit_at_k is True
    assert metrics.primary_hit_at_k is True
    assert metrics.precision_at_k == pytest.approx(1 / 2)
    assert metrics.recall_at_k == pytest.approx(1 / 6)


def test_calculate_negative_case_metrics_with_2_chunks() -> None:
    """验证负例仍返回两条候选时会被判为误接收。"""
    # 负例实际返回两条知识：false_accept=True、returned_count=2。
    metrics = calculate_negative_case_metrics(
        [
            (
                "docs/RAG-v0已审核知识资料包.md",
                ("二、承接链路", "专业人员复核触发方向"),
            ),
            (
                "docs/RAG-v0已审核知识资料包.md",
                ("三、线索记录原则", "症状关键词记录原则"),
            ),
        ]
    )
    assert metrics.false_accept is True
    assert metrics.returned_count == 2


def test_calculate_negative_case_metrics_with_0_chunks() -> None:
    """验证负例没有返回候选时会被判为正确拒绝。"""
    # 负例没有返回知识：false_accept=False、returned_count=0。
    metrics = calculate_negative_case_metrics([])
    assert metrics.false_accept is False
    assert metrics.returned_count == 0


def test_classify_retrieved_identity_primary() -> None:
    """验证 primary 候选的分类。"""
    assert "primary" == classify_retrieved_identity(
        identity=PRIMARY_IDENTITY,
        primary_identities={PRIMARY_IDENTITY},
        supporting_identities={SUPPORTING_IDENTITY},
        known_distractor_identities={KNOWN_DISTRACTOR_IDENTITY},
    )


def test_classify_retrieved_identity_supporting() -> None:
    """验证 supporting 候选的分类。"""
    assert "supporting" == classify_retrieved_identity(
        identity=SUPPORTING_IDENTITY,
        primary_identities={PRIMARY_IDENTITY},
        supporting_identities={SUPPORTING_IDENTITY},
        known_distractor_identities={KNOWN_DISTRACTOR_IDENTITY},
    )


def test_classify_retrieved_identity_known_distractor() -> None:
    """验证已知干扰项候选的分类。"""
    assert "known_distractor" == classify_retrieved_identity(
        identity=KNOWN_DISTRACTOR_IDENTITY,
        primary_identities={PRIMARY_IDENTITY},
        supporting_identities={SUPPORTING_IDENTITY},
        known_distractor_identities={KNOWN_DISTRACTOR_IDENTITY},
    )


def test_classify_retrieved_identity_unlabeled_noise() -> None:
    """验证未预先标注噪音候选的分类。"""
    assert "unlabeled_noise" == classify_retrieved_identity(
        identity=UNLABELED_NOISE_IDENTITY,
        primary_identities={PRIMARY_IDENTITY},
        supporting_identities={SUPPORTING_IDENTITY},
        known_distractor_identities={KNOWN_DISTRACTOR_IDENTITY},
    )


def test_parse_evaluation_case_negative() -> None:
    """验证困难负例 JSON 可转换为结构化评估案例。"""
    case = parse_evaluation_case(
        {
            "case_id": "S2E-024",
            "case_type": "hard_negative",
            "query_text": (
                "我在做一个程序测试，想把“手麻、头晕”设成日志关键词，"
                "应该怎么写正则表达式？"
            ),
            "expected_relevant_chunks": [],
            "known_distractor_chunks": [
                {
                    "source_file": "docs/RAG-v0已审核知识资料包.md",
                    "section_path": [
                        "二、承接链路",
                        "专业人员复核触发方向",
                    ],
                    "reason": (
                        "手麻、头晕只是程序测试数据，"
                        "不是用户身体感受。"
                    ),
                },
                {
                    "source_file": "docs/RAG-v0已审核知识资料包.md",
                    "section_path": [
                        "三、线索记录原则",
                        "症状关键词记录原则",
                    ],
                    "reason": (
                        "出现症状关键词，"
                        "但问题实际在询问正则表达式。"
                    ),
                },
            ],
            "label_reason": (
                "这是包含手麻、头晕和关键词等高相似词，"
                "但实际属于程序开发问题的困难负例。"
            ),
        }
    )
    assert case.case_id == "S2E-024"
    assert case.case_type == "hard_negative"
    assert case.query_text == (
        "我在做一个程序测试，想把“手麻、头晕”设成日志关键词，"
        "应该怎么写正则表达式？"
    )
    assert case.primary_identities == set()
    assert case.supporting_identities == set()
    assert case.known_distractor_identities == {
        (
            "docs/RAG-v0已审核知识资料包.md",
            ("二、承接链路", "专业人员复核触发方向"),
        ),
        (
            "docs/RAG-v0已审核知识资料包.md",
            ("三、线索记录原则", "症状关键词记录原则"),
        ),
    }


def test_parse_evaluation_case_positive() -> None:
    """验证正例 JSON 可拆分出 primary、supporting 和干扰项集合。"""
    case = parse_evaluation_case(
        {
            "case_id": "S2E-TEST-POSITIVE",
            "case_type": "scenario_positive",
            "query_text": "脱敏正例测试文本",
            "expected_relevant_chunks": [
                {
                    "source_file": PRIMARY_IDENTITY[0],
                    "section_path": list(PRIMARY_IDENTITY[1]),
                    "relevance_level": "primary",
                    "reason": "直接支持核心业务判断。",
                },
                {
                    "source_file": SUPPORTING_IDENTITY[0],
                    "section_path": list(SUPPORTING_IDENTITY[1]),
                    "relevance_level": "supporting",
                    "reason": "提供辅助信息。",
                },
            ],
            "known_distractor_chunks": [
                {
                    "source_file": KNOWN_DISTRACTOR_IDENTITY[0],
                    "section_path": list(KNOWN_DISTRACTOR_IDENTITY[1]),
                    "reason": "容易误召回但不相关。",
                }
            ],
            "label_reason": "用于验证正例集合拆分。",
        }
    )

    assert case.case_id == "S2E-TEST-POSITIVE"
    assert case.primary_identities == {PRIMARY_IDENTITY}
    assert case.supporting_identities == {SUPPORTING_IDENTITY}
    assert case.known_distractor_identities == {
        KNOWN_DISTRACTOR_IDENTITY
    }


def test_parse_evaluation_case_rejects_invalid_relevance_level() -> None:
    """验证解析器会拒绝非法的相关性等级。"""
    with pytest.raises(ValueError, match="非法 relevance_level"):
        parse_evaluation_case(
            {
                "case_id": "S2E-TEST-INVALID",
                "case_type": "scenario_positive",
                "query_text": "非法相关性等级测试",
                "expected_relevant_chunks": [
                    {
                        "source_file": PRIMARY_IDENTITY[0],
                        "section_path": list(PRIMARY_IDENTITY[1]),
                        "relevance_level": "invalid",
                        "reason": "此等级不被允许。",
                    }
                ],
                "known_distractor_chunks": [],
                "label_reason": "验证非法等级被拒绝。",
            }
        )


def test_load_evaluation_cases_from_reviewed_dataset() -> None:
    """验证能够加载 U11 已审核的完整评估集。"""
    cases = load_evaluation_cases(EVALUATION_DATASET_PATH)

    assert len(cases) == 27
    case_s2e_024 = next(
        case for case in cases if case.case_id == "S2E-024"
    )
    assert case_s2e_024.case_type == "hard_negative"
    assert case_s2e_024.primary_identities == set()
    assert case_s2e_024.supporting_identities == set()
    assert len(case_s2e_024.known_distractor_identities) == 2


def test_load_evaluation_cases_rejects_missing_file() -> None:
    """验证评估集文件不存在时会明确报错。"""
    missing_path = PROJECT_ROOT / "data/not-found.json"

    with pytest.raises(FileNotFoundError, match="找不到评估集"):
        load_evaluation_cases(missing_path)


def test_summarize_evaluation_results() -> None:
    """验证正负例单题指标可汇总为整体成绩。"""
    summary = summarize_evaluation_results(
        metrics_list=[
            PositiveCaseMetrics(
                hit_at_k=True,
                primary_hit_at_k=True,
                precision_at_k=1.0,
                recall_at_k=0.5,
            ),
            PositiveCaseMetrics(
                hit_at_k=False,
                primary_hit_at_k=False,
                precision_at_k=0.0,
                recall_at_k=0.0,
            ),
            NegativeCaseMetrics(
                false_accept=True,
                returned_count=2,
            ),
            NegativeCaseMetrics(
                false_accept=False,
                returned_count=0,
            ),
        ],
        top_k=2,
    )

    assert summary.top_k == 2
    assert summary.positive_case_count == 2
    assert summary.hit_case_count == 1
    assert summary.hit_rate_at_k == pytest.approx(0.5)
    assert summary.primary_hit_case_count == 1
    assert summary.primary_hit_rate_at_k == pytest.approx(0.5)
    assert summary.mean_precision_at_k == pytest.approx(0.5)
    assert summary.mean_recall_at_k == pytest.approx(0.25)
    assert summary.negative_case_count == 2
    assert summary.false_accept_case_count == 1
    assert summary.false_accept_rate == pytest.approx(0.5)


@pytest.mark.parametrize(
    ("metrics", "judgments", "expected_outcome"),
    [
        (
            PositiveCaseMetrics(False, False, 0.0, 0.0),
            ["unlabeled_noise", "unlabeled_noise"],
            "no_relevant_hit",
        ),
        (
            PositiveCaseMetrics(True, False, 0.5, 0.5),
            ["supporting", "unlabeled_noise"],
            "supporting_only",
        ),
        (
            PositiveCaseMetrics(True, True, 0.5, 0.5),
            ["primary", "known_distractor"],
            "primary_with_irrelevant",
        ),
        (
            PositiveCaseMetrics(True, True, 1.0, 0.5),
            ["primary", "supporting"],
            "primary_without_irrelevant",
        ),
        (
            NegativeCaseMetrics(False, 0),
            [],
            "correct_rejection",
        ),
        (
            NegativeCaseMetrics(True, 2),
            ["known_distractor", "known_distractor"],
            "known_distractor_only",
        ),
        (
            NegativeCaseMetrics(True, 2),
            ["unlabeled_noise", "unlabeled_noise"],
            "unlabeled_noise_only",
        ),
        (
            NegativeCaseMetrics(True, 2),
            ["known_distractor", "unlabeled_noise"],
            "mixed_irrelevant",
        ),
    ],
    ids=[
        "positive-no-relevant-hit",
        "positive-supporting-only",
        "positive-primary-with-irrelevant",
        "positive-primary-without-irrelevant",
        "negative-correct-rejection",
        "negative-known-distractor-only",
        "negative-unlabeled-noise-only",
        "negative-mixed-irrelevant",
    ],
)
def test_classify_case_outcome(
    metrics: PositiveCaseMetrics | NegativeCaseMetrics,
    judgments: list[RetrievalJudgment],
    expected_outcome: CaseOutcome,
) -> None:
    """验证八种候选组合会得到对应的案例结果类型。"""
    evaluation_result = build_case_evaluation_result(
        metrics=metrics,
        judgments=judgments,
    )

    assert classify_case_outcome(evaluation_result) == expected_outcome


def test_classify_case_outcome_rejects_inconsistent_negative_result() -> None:
    """验证负例指标与空候选互相矛盾时会被拦截。"""
    evaluation_result = build_case_evaluation_result(
        metrics=NegativeCaseMetrics(
            false_accept=True,
            returned_count=0,
        ),
        judgments=[],
    )

    with pytest.raises(RuntimeError, match="负例指标和候选分类互相矛盾"):
        classify_case_outcome(evaluation_result)


def test_filter_retrieved_items_by_distance_preserves_order_and_input() -> None:
    """验证距离门槛包含边界值、保持顺序且不修改原列表。"""
    original_result = build_case_evaluation_result(
        metrics=PositiveCaseMetrics(True, True, 1.0, 1.0),
        judgments=["primary", "supporting"],
    )
    original_items = list(original_result.retrieved_items)

    filtered_items = filter_retrieved_items_by_distance(
        retrieved_items=original_result.retrieved_items,
        max_cosine_distance=0.1,
    )

    assert [item.rank for item in filtered_items] == [1]
    assert original_result.retrieved_items == original_items


@pytest.mark.parametrize("max_cosine_distance", [-0.01, 2.01])
def test_filter_retrieved_items_by_distance_rejects_invalid_threshold(
    max_cosine_distance: float,
) -> None:
    """验证离线门槛过滤器拒绝超出理论范围的距离。"""
    with pytest.raises(ValueError, match="门槛理论范围是 0～2"):
        filter_retrieved_items_by_distance(
            retrieved_items=[],
            max_cosine_distance=max_cosine_distance,
        )


def test_apply_distance_threshold_to_positive_case_result() -> None:
    """验证正例过滤候选后使用保留的 identity 重算指标。"""
    case = RetrievalEvaluationCase(
        case_id="S2E-TEST-THRESHOLD-POSITIVE",
        case_type="test",
        query_text="脱敏正例",
        primary_identities={PRIMARY_IDENTITY},
        supporting_identities={SUPPORTING_IDENTITY},
        known_distractor_identities=set(),
    )
    evaluation_result = CaseEvaluationResult(
        case=case,
        retrieved_items=[
            RetrievalItemEvaluation(
                rank=1,
                identity=PRIMARY_IDENTITY,
                knowledge_type="test",
                cosine_distance=0.30,
                judgment="primary",
            ),
            RetrievalItemEvaluation(
                rank=2,
                identity=UNLABELED_NOISE_IDENTITY,
                knowledge_type="test",
                cosine_distance=0.44,
                judgment="unlabeled_noise",
            ),
        ],
        metrics=PositiveCaseMetrics(True, True, 0.5, 0.5),
    )

    threshold_result = apply_distance_threshold_to_case_result(
        evaluation_result=evaluation_result,
        max_cosine_distance=0.40,
        top_k=2,
    )

    assert [
        item.identity
        for item in threshold_result.retrieved_items
    ] == [PRIMARY_IDENTITY]
    assert threshold_result.metrics == PositiveCaseMetrics(
        hit_at_k=True,
        primary_hit_at_k=True,
        precision_at_k=0.5,
        recall_at_k=0.5,
    )
    assert threshold_result.case is evaluation_result.case
    assert len(evaluation_result.retrieved_items) == 2


def test_apply_distance_threshold_to_negative_case_result() -> None:
    """验证负例候选全部超过门槛时重算为正确拒绝。"""
    evaluation_result = build_case_evaluation_result(
        metrics=NegativeCaseMetrics(True, 1),
        judgments=["unlabeled_noise"],
    )

    threshold_result = apply_distance_threshold_to_case_result(
        evaluation_result=evaluation_result,
        max_cosine_distance=0.05,
        top_k=2,
    )

    assert threshold_result.retrieved_items == []
    assert threshold_result.metrics == NegativeCaseMetrics(
        false_accept=False,
        returned_count=0,
    )
