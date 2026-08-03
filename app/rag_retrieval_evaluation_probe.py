from collections import Counter
from pathlib import Path

from sentence_transformers import SentenceTransformer

from app.core.database import SessionLocal
from app.services.knowledge_retrieval_service import retrieve_knowledge_chunks
from app.services.rag_retrieval_evaluation_service import (
    CaseEvaluationResult,
    CaseOutcome,
    NegativeCaseMetrics,
    PositiveCaseMetrics,
    RetrievalItemEvaluation,
    apply_distance_threshold_to_case_result,
    calculate_negative_case_metrics,
    calculate_positive_case_metrics,
    classify_case_outcome,
    classify_retrieved_identity,
    load_evaluation_cases,
    summarize_evaluation_results,
)

MODEL_NAME = "BAAI/bge-small-zh-v1.5"
PROJECT_ROOT = Path(__file__).resolve().parents[1]
EVALUATION_DATASET_PATH = (
    PROJECT_ROOT / "data/Stage2-RAG检索评估集-v0.json"
)
TOP_K = 2
MAX_COSINE_DISTANCE_CANDIDATES = [0.50, 0.45, 0.40, 0.35]


def evaluate_case(
    case,
    embedding_model,
    db_session,
) -> CaseEvaluationResult:
    """执行一条案例的真实 Top2 检索，并打印候选分类与单题指标。"""
    # 接收 case、embedding_model、db_session
    # → 执行 Top2 检索
    # → 生成 identities
    # → 按排名打印每条结果及其分类
    # → 判断案例是正例还是负例
    #     正例：计算四项正例指标
    #     负例：计算 false_accept 和 returned_count
    print("=" * 80)
    print(f"case_id: {case.case_id}")
    print(f"query_text: {case.query_text}")

    results = retrieve_knowledge_chunks(
        query_text=case.query_text,
        top_k=TOP_K,
        embedding_model=embedding_model,
        embedding_model_name=MODEL_NAME,
        db_session=db_session,
    )

    identities = [(result.source_file, result.section_path) for result in results]
    retrieved_items = []

    for rank, (result, identity) in enumerate(
        zip(results, identities),
        start=1,
    ):
        retrieval_judgment = classify_retrieved_identity(
            identity=identity,
            primary_identities=case.primary_identities,
            supporting_identities=case.supporting_identities,
            known_distractor_identities=case.known_distractor_identities,
        )

        retrieved_items.append(
            RetrievalItemEvaluation(
                rank=rank,
                identity=identity,
                knowledge_type=result.knowledge_type,
                cosine_distance=result.cosine_distance,
                judgment=retrieval_judgment,
            )
        )

        print(f"排名：{rank}")
        print(f"章节路径：{' > '.join(result.section_path)}")
        print(f"余弦距离：{result.cosine_distance:.6f}")
        print(f"知识类型：{result.knowledge_type}")
        print(f"测评分类：{retrieval_judgment}")

    all_relevant_identities = (
        case.primary_identities | case.supporting_identities
    )

    if all_relevant_identities:
        # 正例
        metrics = calculate_positive_case_metrics(
            primary_identities=case.primary_identities,
            supporting_identities=case.supporting_identities,
            actual_top_k_identities=identities,
            top_k=TOP_K,
        )
        print(f"Hit@{TOP_K}：{metrics.hit_at_k}")
        print(f"Primary Hit@{TOP_K}：{metrics.primary_hit_at_k}")
        print(f"Precision@{TOP_K}：{metrics.precision_at_k:.2%}")
        print(f"Recall@{TOP_K}：{metrics.recall_at_k:.2%}")
    else:
        # 负例
        metrics = calculate_negative_case_metrics(identities)
        print(f"false_accept：{metrics.false_accept}")
        print(f"returned_count：{metrics.returned_count}")

    return CaseEvaluationResult(
        case=case,
        retrieved_items=retrieved_items,
        metrics=metrics,
    )


def main() -> None:
    """批量运行 27 条案例，打印无门槛基线和分组错误统计。"""
    # 加载 27 条评估 case
    # -> 加载 BGE small
    # -> 复用同一个数据库 session 遍历全部 case
    # -> 保存每条 case 及其正例或负例指标
    cases = load_evaluation_cases(EVALUATION_DATASET_PATH)
    embedding_model = SentenceTransformer(MODEL_NAME, device="cpu")
    case_evaluation_results: list[CaseEvaluationResult] = []

    with SessionLocal() as db_session:
        for case in cases:
            case_evaluation_result = evaluate_case(case, embedding_model, db_session)
            case_evaluation_results.append(case_evaluation_result)

    case_outcomes: list[tuple[CaseEvaluationResult, CaseOutcome]] = [
        (result, classify_case_outcome(result))
        for result in case_evaluation_results
    ]

    outcome_counts = Counter(
        outcome
        for _, outcome in case_outcomes
    )

    print("案例结果分类：")

    for outcome, count in outcome_counts.items():
        case_ids = [
            result.case.case_id
            for result, current_outcome in case_outcomes
            if current_outcome == outcome
        ]
        print(f"{outcome}：{count}，案例：{', '.join(case_ids)}")

    print(f"分类总数：{sum(outcome_counts.values())}")

    summary = summarize_evaluation_results(
        metrics_list=[
            result.metrics
            for result in case_evaluation_results
        ],
        top_k=TOP_K,
    )

    print("=" * 80)
    print("U12 无资料不足门槛检索基线")
    print(f"Embedding 模型：{MODEL_NAME}")
    print(f"TopK：{summary.top_k}")
    print(f"完成案例数：{len(case_evaluation_results)}")
    print(f"正例数量：{summary.positive_case_count}")
    print(
        f"Hit@{TOP_K}：{summary.hit_case_count}/"
        f"{summary.positive_case_count} "
        f"({summary.hit_rate_at_k:.2%})"
    )
    print(
        f"Primary Hit@{TOP_K}：{summary.primary_hit_case_count}/"
        f"{summary.positive_case_count} "
        f"({summary.primary_hit_rate_at_k:.2%})"
    )
    print(
        f"平均 Precision@{TOP_K}："
        f"{summary.mean_precision_at_k:.2%}"
    )
    print(
        f"平均 Recall@{TOP_K}："
        f"{summary.mean_recall_at_k:.2%}"
    )
    print(f"负例数量：{summary.negative_case_count}")
    print(
        f"负例误接收：{summary.false_accept_case_count}/"
        f"{summary.negative_case_count} "
        f"({summary.false_accept_rate:.2%})"
    )

    # 按 case_type 统计结果分类
    print("=" * 80)
    print("按 case_type 统计结果分类")
    case_type_outcome_counts: dict[str, Counter[CaseOutcome]] = {}
    for result, outcome in case_outcomes:
        case_type = result.case.case_type
        if case_type not in case_type_outcome_counts:
            case_type_outcome_counts[case_type] = Counter()
        case_type_outcome_counts[case_type][outcome] += 1
    for case_type, counter in case_type_outcome_counts.items():
        print("-" * 80)
        print(f"case_type: {case_type}")
        for item, cnt in counter.items():
            print(f"{item}: {cnt}")
    case_type_case_count = sum(
        sum(counter.values())
        for counter in case_type_outcome_counts.values()
    )
    print(f"case_type 案例总数：{case_type_case_count}")

    # 统计无关候选来自哪些 knowledge_type
    print("=" * 80)
    print("统计无关候选来自哪些 knowledge_type")
    irrelevant_knowledge_type_counts: Counter[str] = Counter()
    for result in case_evaluation_results:
        for item in result.retrieved_items:
            if item.judgment in {
                "known_distractor",
                "unlabeled_noise",
            }:
                irrelevant_knowledge_type_counts[item.knowledge_type] += 1
    for item, cnt in irrelevant_knowledge_type_counts.items():
        print(f"{item}: {cnt}")
    irrelevant_item_count = sum(
        irrelevant_knowledge_type_counts.values()
    )
    print(f"无关候选总数：{irrelevant_item_count}")

    baseline_retrieved_item_count = sum(
        len(result.retrieved_items)
        for result in case_evaluation_results
    )
    baseline_relevant_item_count = (
        baseline_retrieved_item_count - irrelevant_item_count
    )
    baseline_accepted_candidate_purity = (
        baseline_relevant_item_count / baseline_retrieved_item_count
    )

    print("=" * 80)
    print("U13 资料不足门槛对比")
    print("无门槛基线")
    print(f"放行候选数：{baseline_retrieved_item_count}")
    print(f"相关放行数：{baseline_relevant_item_count}")
    print(
        "总体放行候选纯度："
        f"{baseline_accepted_candidate_purity:.2%}"
    )
    print(
        "负例正确拒绝："
        f"{summary.negative_case_count - summary.false_accept_case_count}/"
        f"{summary.negative_case_count} "
        f"({1 - summary.false_accept_rate:.2%})"
    )

    for max_cosine_distance in MAX_COSINE_DISTANCE_CANDIDATES:
        valid_retrieved_items: list[RetrievalItemEvaluation] = []
        threshold_metrics: list[
            PositiveCaseMetrics | NegativeCaseMetrics
        ] = []

        for result in case_evaluation_results:
            valid_result = apply_distance_threshold_to_case_result(
                evaluation_result=result,
                max_cosine_distance=max_cosine_distance,
                top_k=TOP_K,
            )
            valid_retrieved_items.extend(valid_result.retrieved_items)
            threshold_metrics.append(valid_result.metrics)

        if valid_retrieved_items:
            relevant_retrieved_item_count = len([
                item
                for item in valid_retrieved_items
                if item.judgment in {"primary", "supporting"}
            ])
            accepted_candidate_purity = (
                relevant_retrieved_item_count
                / len(valid_retrieved_items)
            )
        else:
            relevant_retrieved_item_count = 0
            accepted_candidate_purity = None

        threshold_summary = summarize_evaluation_results(
            metrics_list=threshold_metrics,
            top_k=TOP_K,
        )
        correct_rejection_case_count = (
            threshold_summary.negative_case_count
            - threshold_summary.false_accept_case_count
        )
        correct_rejection_case_rate = (
            1 - threshold_summary.false_accept_rate
        )

        print("-" * 80)
        print(f"最大余弦距离：{max_cosine_distance:.2f}")
        print(
            f"Hit@{TOP_K}：{threshold_summary.hit_case_count}/"
            f"{threshold_summary.positive_case_count} "
            f"({threshold_summary.hit_rate_at_k:.2%})"
        )
        print(
            f"Primary Hit@{TOP_K}："
            f"{threshold_summary.primary_hit_case_count}/"
            f"{threshold_summary.positive_case_count} "
            f"({threshold_summary.primary_hit_rate_at_k:.2%})"
        )
        print(
            f"平均 Precision@{TOP_K}："
            f"{threshold_summary.mean_precision_at_k:.2%}"
        )
        print(
            f"平均 Recall@{TOP_K}："
            f"{threshold_summary.mean_recall_at_k:.2%}"
        )
        print(f"放行候选数：{len(valid_retrieved_items)}")
        print(f"相关放行数：{relevant_retrieved_item_count}")
        if accepted_candidate_purity is None:
            print("总体放行候选纯度：N/A")
        else:
            print(
                "总体放行候选纯度："
                f"{accepted_candidate_purity:.2%}"
            )
        print(
            f"负例正确拒绝：{correct_rejection_case_count}/"
            f"{threshold_summary.negative_case_count} "
            f"({correct_rejection_case_rate:.2%})"
        )

if __name__ == "__main__":
    main()
