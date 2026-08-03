import json
from dataclasses import dataclass
from pathlib import Path
from statistics import mean
from typing import Any, Literal


RetrievalJudgment = Literal[
    "primary",
    "supporting",
    "known_distractor",
    "unlabeled_noise",
]

CaseOutcome = Literal[
    "no_relevant_hit",
    "supporting_only",
    "primary_with_irrelevant",
    "primary_without_irrelevant",
    "correct_rejection",
    "known_distractor_only",
    "unlabeled_noise_only",
    "mixed_irrelevant",
]

ChunkIdentity = tuple[str, tuple[str, ...]]


@dataclass(frozen=True)
class PositiveCaseMetrics:
    hit_at_k: bool
    primary_hit_at_k: bool
    precision_at_k: float
    recall_at_k: float


@dataclass(frozen=True)
class NegativeCaseMetrics:
    false_accept: bool
    returned_count: int


@dataclass(frozen=True)
class RetrievalEvaluationSummary:
    top_k: int
    positive_case_count: int
    hit_case_count: int
    hit_rate_at_k: float
    primary_hit_case_count: int
    primary_hit_rate_at_k: float
    mean_precision_at_k: float
    mean_recall_at_k: float
    negative_case_count: int
    false_accept_case_count: int
    false_accept_rate: float


@dataclass
class RetrievalEvaluationCase:
    case_id: str
    case_type: str
    query_text: str
    primary_identities: set[ChunkIdentity]
    supporting_identities: set[ChunkIdentity]
    known_distractor_identities: set[ChunkIdentity]


@dataclass(frozen=True)
class RetrievalItemEvaluation:
    rank: int
    identity: ChunkIdentity
    knowledge_type: str
    cosine_distance: float
    judgment: RetrievalJudgment


@dataclass
class CaseEvaluationResult:
    case: RetrievalEvaluationCase
    retrieved_items: list[RetrievalItemEvaluation]
    metrics: PositiveCaseMetrics | NegativeCaseMetrics


def calculate_positive_case_metrics(
    primary_identities: set[ChunkIdentity],
    supporting_identities: set[ChunkIdentity],
    actual_top_k_identities: list[ChunkIdentity],
    top_k: int,
) -> PositiveCaseMetrics:
    """对比正例的实际 TopK 与人工相关集合，计算单题检索指标。"""
    # 全部相关集合 = primary 集合 ∪ supporting 集合
    # 实际身份集合 = actual TopK 转成集合
    all_identities_set = primary_identities.union(supporting_identities)
    actual_top_k_identities_set = set(actual_top_k_identities)

    # 命中的相关集合 = 实际集合 ∩ 全部相关集合
    # 命中的 primary 集合 = 实际集合 ∩ primary 集合
    hit_retrieval_set = actual_top_k_identities_set.intersection(all_identities_set)
    hit_primary_set = actual_top_k_identities_set.intersection(primary_identities)

    return PositiveCaseMetrics(
        hit_at_k=len(hit_retrieval_set) != 0,
        primary_hit_at_k=len(hit_primary_set) != 0,
        precision_at_k=len(hit_retrieval_set) / top_k,
        recall_at_k=len(hit_retrieval_set) / len(all_identities_set),
    )


def calculate_negative_case_metrics(
    actual_top_k_identities: list[ChunkIdentity],
) -> NegativeCaseMetrics:
    """根据负例是否仍返回候选，计算误接收结果和返回数量。"""
    # 实际返回列表非空
    # -> false_accept = True
    # -> returned_count = 实际返回数量
    if actual_top_k_identities:
        return NegativeCaseMetrics(
            false_accept=True,
            returned_count=len(actual_top_k_identities),
        )
    # 实际返回列表为空
    # -> false_accept = False
    # -> returned_count = 0
    return NegativeCaseMetrics(
        false_accept=False,
        returned_count=0,
    )


def classify_retrieved_identity(
    identity: ChunkIdentity,
    primary_identities: set[ChunkIdentity],
    supporting_identities: set[ChunkIdentity],
    known_distractor_identities: set[ChunkIdentity],
) -> RetrievalJudgment:
    """将一条实际召回结果归入人工定义的四种相关性类别。"""
    if identity in primary_identities:
        return "primary"
    elif identity in supporting_identities:
        return "supporting"
    elif identity in known_distractor_identities:
        return "known_distractor"
    else:
        return "unlabeled_noise"


def parse_evaluation_case(
    case_data: dict[str, Any],
) -> RetrievalEvaluationCase:
    """把评估集中的一条原始 JSON 数据转换为程序使用的评估案例。"""
    primary_identities: set[ChunkIdentity] = set()
    supporting_identities: set[ChunkIdentity] = set()
    known_distractor_identities: set[ChunkIdentity] = set()

    for chunk in case_data["expected_relevant_chunks"]:
        source_file = chunk["source_file"]
        section_path = tuple(chunk["section_path"])
        relevance_level = chunk["relevance_level"]

        chunk_identity = (source_file, section_path)
        if relevance_level == "primary":
            primary_identities.add(chunk_identity)
        elif relevance_level == "supporting":
            supporting_identities.add(chunk_identity)
        else:
            raise ValueError(
                f"非法 relevance_level: {relevance_level}, "
                f"chunk_identity: {chunk_identity}"
            )

    for chunk in case_data["known_distractor_chunks"]:
        source_file = chunk["source_file"]
        section_path = tuple(chunk["section_path"])
        known_distractor_identities.add((source_file, section_path))

    return RetrievalEvaluationCase(
        case_id=case_data["case_id"],
        case_type=case_data["case_type"],
        query_text=case_data["query_text"],
        primary_identities=primary_identities,
        supporting_identities=supporting_identities,
        known_distractor_identities=known_distractor_identities,
    )


def load_evaluation_cases(
    dataset_path: Path,
) -> list[RetrievalEvaluationCase]:
    """读取并校验评估集文件，返回全部结构化评估案例。"""
    if not dataset_path.is_file():
        raise FileNotFoundError(f"找不到评估集：{dataset_path}")

    dataset_data = json.loads(dataset_path.read_text(encoding="utf-8"))
    case_data_list = dataset_data.get("cases")
    if not isinstance(case_data_list, list) or not case_data_list:
        raise ValueError("评估集 cases 必须是非空列表")

    return [
        parse_evaluation_case(case_data)
        for case_data in case_data_list
    ]


def summarize_evaluation_results(
    metrics_list: list[PositiveCaseMetrics | NegativeCaseMetrics],
    top_k: int,
) -> RetrievalEvaluationSummary:
    """汇总全部正负例的单题指标，生成检索基线总成绩。"""
    positive_metrics = [
        metric
        for metric in metrics_list
        if isinstance(metric, PositiveCaseMetrics)
    ]
    positive_case_count = len(positive_metrics)
    hit_case_count = len([
        metric
        for metric in positive_metrics
        if metric.hit_at_k
    ])
    hit_rate_at_k = hit_case_count / positive_case_count
    primary_hit_case_count = len([
        metric
        for metric in positive_metrics
        if metric.primary_hit_at_k
    ])
    primary_hit_rate_at_k = primary_hit_case_count / positive_case_count
    mean_recall_at_k = mean([
        metric.recall_at_k
        for metric in positive_metrics
    ])
    mean_precision_at_k = mean([
        metric.precision_at_k
        for metric in positive_metrics
    ])

    negative_metrics = [
        metric
        for metric in metrics_list
        if isinstance(metric, NegativeCaseMetrics)
    ]
    negative_case_count = len(negative_metrics)
    false_accept_case_count = len([
        metric
        for metric in negative_metrics
        if metric.false_accept
    ])
    false_accept_rate = false_accept_case_count / negative_case_count

    return RetrievalEvaluationSummary(
        top_k=top_k,
        positive_case_count=positive_case_count,
        hit_case_count=hit_case_count,
        hit_rate_at_k=hit_rate_at_k,
        primary_hit_case_count=primary_hit_case_count,
        primary_hit_rate_at_k=primary_hit_rate_at_k,
        mean_recall_at_k=mean_recall_at_k,
        mean_precision_at_k=mean_precision_at_k,
        negative_case_count=negative_case_count,
        false_accept_case_count=false_accept_case_count,
        false_accept_rate=false_accept_rate,
    )


def classify_case_outcome(
    evaluation_result: CaseEvaluationResult,
) -> CaseOutcome:
    """结合单题指标与候选分类，归纳整道案例的结果类型。"""
    metrics = evaluation_result.metrics
    judgments = [
        item.judgment
        for item in evaluation_result.retrieved_items
    ]

    if isinstance(metrics, PositiveCaseMetrics):
        if not metrics.hit_at_k:
            return "no_relevant_hit"
        elif not metrics.primary_hit_at_k:
            return "supporting_only"
        elif (
            "known_distractor" in judgments
            or "unlabeled_noise" in judgments
        ):
            return "primary_with_irrelevant"
        else:
            return "primary_without_irrelevant"
    elif isinstance(metrics, NegativeCaseMetrics):
        if not metrics.false_accept:
            return "correct_rejection"
        elif (
            "known_distractor" in judgments
            and "unlabeled_noise" in judgments
        ):
            return "mixed_irrelevant"
        elif (
            "known_distractor" in judgments
            and "unlabeled_noise" not in judgments
        ):
            return "known_distractor_only"
        elif (
            "known_distractor" not in judgments
            and "unlabeled_noise" in judgments
        ):
            return "unlabeled_noise_only"
        else:
            raise RuntimeError("负例指标和候选分类互相矛盾")
    else:
        raise ValueError("evaluation_result.metrics 类型错误")


def filter_retrieved_items_by_distance(
    retrieved_items: list[RetrievalItemEvaluation],
    max_cosine_distance: float,
) -> list[RetrievalItemEvaluation]:
    """按余弦距离门槛过滤候选，并保持原有检索顺序。"""
    if not 0 <= max_cosine_distance <= 2:
        raise ValueError("门槛理论范围是 0～2")
    return [
        item
        for item in retrieved_items
        if item.cosine_distance <= max_cosine_distance
    ]


def apply_distance_threshold_to_case_result(
    evaluation_result: CaseEvaluationResult,
    max_cosine_distance: float,
    top_k: int,
) -> CaseEvaluationResult:
    """对单题结果应用距离门槛，并按过滤后的候选重新计算指标。"""
    valid_retrieved_items = filter_retrieved_items_by_distance(
        retrieved_items=evaluation_result.retrieved_items,
        max_cosine_distance=max_cosine_distance,
    )
    actual_top_k_identities = [item.identity for item in valid_retrieved_items]
    case = evaluation_result.case

    if case.primary_identities.union(case.supporting_identities):
        metrics = calculate_positive_case_metrics(
            primary_identities=case.primary_identities,
            supporting_identities=case.supporting_identities,
            actual_top_k_identities=actual_top_k_identities,
            top_k=top_k,
        )
    else:
        metrics = calculate_negative_case_metrics(
            actual_top_k_identities=actual_top_k_identities
        )

    return CaseEvaluationResult(
        case=case,
        retrieved_items=valid_retrieved_items,
        metrics=metrics,
    )
