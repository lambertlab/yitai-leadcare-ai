"""运行 Stage3-U11 冻结试卷并写出与人工标准分离的草稿报告。"""

import argparse
import os
from pathlib import Path

from app.core.deepseek import get_deepseek_client
from app.schemas.analytics_evaluation_result import AnalyticsEvaluationRunReport
from app.services.analytics_evaluation_run_service import (
    load_frozen_evaluation_dataset,
    run_evaluation_draft,
)


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATASET_PATH = (
    PROJECT_ROOT / "data/Stage3-智能问数评测集-v0.json"
)


def _build_parser() -> argparse.ArgumentParser:
    """定义真实 U11 草稿运行所需的显式命令行参数。"""
    parser = argparse.ArgumentParser(
        description=(
            "运行冻结 U11 试卷，生成尚待人工 SQL 语义审阅的独立草稿报告。"
        ),
    )
    parser.add_argument(
        "--dataset",
        type=Path,
        default=DEFAULT_DATASET_PATH,
        help="冻结评测集路径；默认使用 Stage3 v0。",
    )
    parser.add_argument(
        "--output",
        type=Path,
        required=True,
        help="新的草稿报告输出路径；已存在文件不会被覆盖。",
    )
    parser.add_argument(
        "--code-version",
        required=True,
        help="能够识别本次工作树代码的版本说明。",
    )
    parser.add_argument(
        "--run-id",
        help="可选稳定运行标识；不传时按开始时间生成。",
    )
    return parser


def _print_draft_summary(
    report_path: Path,
    report: AnalyticsEvaluationRunReport,
) -> None:
    """打印不冒充最终通过率的草稿规模和待审阅数量。"""
    actual_case_runs = report.actual_case_runs
    case_assessments = report.case_assessments
    diagnostics = report.isolated_query_diagnostics
    parsing_success_count = sum(
        item.question_parsing.status == "succeeded"
        for item in actual_case_runs
    )
    pending_end_to_end_count = sum(
        item.end_to_end_passed is None
        for item in case_assessments
    )
    pending_diagnostic_count = sum(
        item.passed is None for item in diagnostics
    )
    pending_review_count = sum(
        review.status == "pending"
        for assessment in case_assessments
        for review in assessment.sql_semantic_reviews
    ) + sum(
        review.status == "pending"
        for diagnostic in diagnostics
        for review in diagnostic.sql_semantic_reviews
    )

    print(f"草稿报告：{report_path}")
    print(f"自然语言端到端案例：{len(actual_case_runs)}")
    print(f"自然语言解析成功：{parsing_success_count}/{len(actual_case_runs)}")
    print(f"端到端待人工审阅：{pending_end_to_end_count}")
    print(f"人工意图分层诊断：{len(diagnostics)}")
    print(f"分层诊断待人工审阅：{pending_diagnostic_count}")
    print(f"待审阅 SQL 语义要求：{pending_review_count}")
    print("当前报告 finalized=false，不包含最终通过率。")


def main() -> None:
    """使用真实 DeepSeek 与 reader 运行双轨基线并写出新草稿文件。"""
    args = _build_parser().parse_args()
    output_path = args.output.resolve()
    if output_path.exists():
        raise FileExistsError(f"拒绝覆盖已有评测报告：{output_path}")
    output_path.parent.mkdir(parents=True, exist_ok=True)

    dataset, dataset_sha256 = load_frozen_evaluation_dataset(
        args.dataset.resolve()
    )
    client = get_deepseek_client()
    model_name = os.getenv("DEEPSEEK_MODEL", "deepseek-v4-flash")
    report = run_evaluation_draft(
        dataset=dataset,
        dataset_sha256=dataset_sha256,
        code_version=args.code_version,
        question_parsing_client=client,
        question_parsing_model=model_name,
        sql_generation_client=client,
        sql_generation_model=model_name,
        run_id=args.run_id,
    )

    output_path.write_text(
        report.model_dump_json(indent=2) + "\n",
        encoding="utf-8",
    )
    _print_draft_summary(output_path, report)


if __name__ == "__main__":
    main()
